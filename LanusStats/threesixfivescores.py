import pandas as pd
import requests
import logging
from PIL import Image
import re
from io import BytesIO
from .functions import get_possible_leagues_for_page
from .exceptions import MatchDoesntHaveInfo, PlayerDoesntHaveInfo, ThreeSixFiveScoresConnectionError
from .config import headers
import time
import numpy as np

logger = logging.getLogger(__name__)


class ThreeSixFiveScores:

    def _get(self, url):
        """GET a 365Scores, con error claro si bloquean el pedido o no responden."""
        try:
            response = requests.get(url, headers=headers, timeout=20)
        except requests.exceptions.RequestException as e:
            raise ThreeSixFiveScoresConnectionError(type(e).__name__)
        time.sleep(1)
        if not response.ok:
            raise ThreeSixFiveScoresConnectionError(f'HTTP {response.status_code}')
        return response

    def _get_json(self, url):
        response = self._get(url)
        try:
            return response.json()
        except ValueError:
            raise ThreeSixFiveScoresConnectionError(f'respuesta que no es JSON: {response.text[:100]!r}')

    def parse_dataframe(self, objeto):
        df = pd.DataFrame(objeto['rows'])
        df_1 = df['entity'].apply(pd.Series)
        df_2 = df['stats'].apply(pd.Series)[0].apply(pd.Series)
        df_concat = pd.concat([df_1, df_2], axis=1)[['id', 'name', 'positionName', 'value']]
        df_concat['estadistica'] = objeto['name']
        return df_concat

    def get_league_top_players_stats(self, league):
        """Get top performers of certain statistics for a league and a season

        Args:
            league (str): Possible leagues in get_available_leagues("365Scores").
                          The page don't show stats from previous seasons.

        Returns:
            total_df: DataFrame with all the stats, values and players.
        """
        leagues = get_possible_leagues_for_page(league, None, '365Scores')
        league_id = leagues[league]['id']
        stats = self._get_json(f'https://webws.365scores.com/web/stats/?appTypeId=5&langId=29&timezoneName=America/Buenos_Aires&userCountryId=382&competitions={league_id}&competitors=&withSeasons=true')
        general_stats = ((stats.get('stats') or {}).get('athletesStats') or {}).get('tables', [])
        if not general_stats:
            logger.warning('365Scores no tiene estadísticas de jugadores para %s en este momento.', league)
        total_df = pd.DataFrame()
        for i in range(len(general_stats)):
            objeto = general_stats[i]
            stats_df = self.parse_dataframe(objeto)
            total_df = pd.concat([total_df, stats_df])
        return total_df
    
    def get_ids(self, match_url):
        """Extracts ids from a 365Scores match URL.

        Args:
            match_url (str): 365Scores match URL

        Returns:
            id_1, id_2: matchup id and game id.
        """
        match = re.search(r'-(\d+-\d+-\d+)', match_url)
        id_1 = match.group(1) if match else None
    
        match = re.search(r'id=(\d+)', match_url)
        id_2 = match.group(1) if match else None

        return id_1, id_2
    
    def get_match_data(self, match_url):
        """Get data from a match and scrape it.

        Args:
            match_url (url): 365Scores match URL. Example: https://www.365scores.com/es-mx/football/match/copa-de-la-liga-profesional-7214/lanus-union-santa-fe-869-7206-7214#id=4033824

        Returns:
            match_data: Json with game data.
        """
        
        matchup_id, game_id = self.get_ids(match_url)
        data = self._get_json(f'https://webws.365scores.com/web/game/?appTypeId=5&langId=29&timezoneName=America/Buenos_Aires&userCountryId=382&gameId={game_id}&matchupId={matchup_id}&topBookmaker=14')
        if 'game' not in data:
            raise MatchDoesntHaveInfo(match_url)
        return data['game']
    
    def get_requests_stats(self, match_url):
        """Request to stats of a match

        Args:
            match_url (str): 65Scores match URL.

        Returns:
            response: JSON with the response of the request.
        """
        matchup_id, game_id = self.get_ids(match_url)
        return self._get(f'https://webws.365scores.com/web/game/stats/?appTypeId=5&langId=29&timezoneName=America/Buenos_Aires&userCountryId=382&games={game_id}')
    
    def get_match_general_stats(self, match_url):
        """Get data from a match and scrape it. Requests about general stats.

        Args:
            match_url (url): 365Scores match URL. Example: https://www.365scores.com/es-mx/football/match/copa-de-la-liga-profesional-7214/lanus-union-santa-fe-869-7206-7214#id=4033824

        Returns:
            match_stats: Json with game stats.
        """
        
        data = self.get_requests_stats(match_url).json()
        if not data.get('statistics'):
            raise MatchDoesntHaveInfo(match_url)
        match_stats = pd.DataFrame(data['statistics'])
        home, away = data['competitors'][:2]
        match_stats['team_name'] = np.where(match_stats['competitorId'] == home['id'], home['name'], away['name'])
        return match_stats
    
    def get_match_time_stats(self, match_url):
        """Get time match stats

        Args:
            match_url (str): 365Scores match URL. Example: https://www.365scores.com/es-mx/football/match/copa-de-la-liga-profesional-7214/lanus-union-santa-fe-869-7206-7214#id=4033824

        Returns:
            game_statistics: JSON with various stats about time played and wasted in a match.
        """
        
        response = self.get_requests_stats(match_url)
        try:
            game_statistics = response.json()['actualGameStatistics']
        except KeyError:
            raise MatchDoesntHaveInfo(match_url)
        
        return game_statistics
    
    def get_match_shotmap(self, match_url):
        """Scrape shotmap from the page as a DataFrame, if the match has it.

        Args:
            match_url (url): 365Scores match URL. Example: https://www.365scores.com/es-mx/football/match/copa-de-la-liga-profesional-7214/lanus-union-santa-fe-869-7206-7214#id=4033824

        Returns:
            df: DataFrame with all the shot details from any shot shown in 365Scores UI.
        """
        match_data = self.get_match_data(match_url)
        try:
            json_tiros = match_data['chartEvents']['events']
        except KeyError:
            raise MatchDoesntHaveInfo(match_url)
        df = pd.DataFrame(json_tiros)
        df['xgot'] = df.xgot.str.replace('-','0')
        df[['xg', 'xgot']] = df[['xg', 'xgot']].astype(float)
        df = pd.concat([df, df['outcome'].apply(pd.Series).rename(columns={'name': 'shot_outcome'})],axis=1).drop(columns='outcome')
        return df
    
    def get_players_info(self, match_url):
        """Get players info for a certain match

        Args:
            match_url (url): 365Scores match URL. Example: https://www.365scores.com/es-mx/football/match/copa-de-la-liga-profesional-7214/lanus-union-santa-fe-869-7206-7214#id=4033824

        Returns:
            teams_df: Player data for a match as a DataFrame.
        """
        match_data = self.get_match_data(match_url)
        teams_json = match_data['members']
        teams_df = pd.DataFrame(teams_json)
        return teams_df
    
    def get_team_data(self, match_url):
        values = ['home', 'away']
        names = []
        ids = []
        colors = []
        match_data = self.get_match_data(match_url)
        for value in values:
            name = match_data[f'{value}Competitor']['name']
            id = match_data[f'{value}Competitor']['id']
            color = match_data[f'{value}Competitor']['color']
            names.append(name), ids.append(id), colors.append(color)
        
        home = {
            'name': names[0],
            'id': ids[0],
            'color': colors[0]
        }
        
        away = {
            'name': names[1],
            'id': ids[1],
            'color': colors[1]
        }
        
        return home, away
    
    def get_general_match_stats(self, match_url):
        """Get general statistics for teams from a match

        Args:
            match_url (url): 365Scores match URL. Example: https://www.365scores.com/es-mx/football/match/copa-de-la-liga-profesional-7214/lanus-union-santa-fe-869-7206-7214#id=4033824

        Returns:
            df_total: DataFrame with the data from both teams in a match.
        """
        match_stats = self.get_match_general_stats(match_url)
        df_total = match_stats[['name', 'categoryName', 'value', 'team_name']].rename(columns={'team_name': 'equipo'})
        return df_total.reset_index(drop=True)

    def get_player_heatmap_match(self, player, match_url):
        """Get player heatmap for a certain match.

        Args:
            player (str): Player name, must be the same as it shows in the 365Scores page
            match_url (url): 365Scores match URL. Example: https://www.365scores.com/es-mx/football/match/copa-de-la-liga-profesional-7214/lanus-union-santa-fe-869-7206-7214#id=4033824

        Returns:
            heatmap_image: Image of the
        """
        match_data = self.get_match_data(match_url)
        players = [
            member
            for side in ('home', 'away')
            for member in (match_data[f'{side}Competitor'].get('lineups') or {}).get('members', [])
        ]
        if not any('heatMap' in member for member in players):
            raise MatchDoesntHaveInfo(match_url)
        df_players = pd.DataFrame(players)
        players_total = pd.DataFrame(match_data['members'])
        df_players = df_players.merge(players_total, on='id', how='left')
        heatmap_urls = df_players.loc[df_players['name'] == player, 'heatMap'].dropna()
        if heatmap_urls.empty:
            raise PlayerDoesntHaveInfo(player)
        heatmap = self._get(heatmap_urls.iloc[0])
        heatmap_image = Image.open(BytesIO(heatmap.content))
        return heatmap_image
