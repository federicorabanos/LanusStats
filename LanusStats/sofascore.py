import time
from datetime import datetime
from typing import Optional
from urllib.parse import quote
import numpy as np
from curl_cffi import requests as cffi_requests
from .functions import get_possible_leagues_for_page, pd, get_random_rate_sleep, validate_search
from .exceptions import InvalidSeasonException, InvalidStrType, LeagueDoesntHaveInfo, MatchDoesntHaveInfo, PlayerDoesntHaveInfo, SofaScoreConnectionError


class SofaScore:

    def __init__(self) -> None:
        self.league_stats_fields = [
            'goals',
            'yellowCards',
            'redCards',
            'groundDuelsWon',
            'groundDuelsWonPercentage',
            'aerialDuelsWon',
            'aerialDuelsWonPercentage',
            'successfulDribbles',
            'successfulDribblesPercentage',
            'tackles',
            'assists',
            'accuratePassesPercentage',
            'totalDuelsWon',
            'totalDuelsWonPercentage',
            'minutesPlayed',
            'wasFouled',
            'fouls',
            'dispossessed',
            'possesionLost',
            'appearances',
            'started',
            'saves',
            'cleanSheets',
            'savedShotsFromInsideTheBox',
            'savedShotsFromOutsideTheBox',
            'goalsConcededInsideTheBox',
            'goalsConcededOutsideTheBox',
            'highClaims',
            'successfulRunsOut',
            'punches',
            'runsOut',
            'accurateFinalThirdPasses',
            'bigChancesCreated',
            'accuratePasses',
            'keyPasses',
            'accurateCrosses',
            'accurateCrossesPercentage',
            'accurateLongBalls',
            'accurateLongBallsPercentage',
            'interceptions',
            'clearances',
            'dribbledPast',
            'bigChancesMissed',
            'totalShots',
            'shotsOnTarget',
            'blockedShots',
            'goalConversionPercentage',
            'hitWoodwork',
            'offsides',
            'expectedGoals',
            'errorLeadToGoal',
            'errorLeadToShot',
            'passToAssist',
            'rating'
            ]
        self.base_url = 'https://www.sofascore.com/'
        self._session = None

    def __enter__(self) -> 'SofaScore':
        return self

    def __exit__(self, *_) -> None:
        self.close()

    def close(self) -> None:
        """Close the persistent HTTP session and free resources."""
        if self._session is not None:
            try:
                self._session.close()
            except Exception:
                pass
            self._session = None

    def get_match_id(self, match_url: str) -> str:
        """Get match id for any match.

        Args:
            match_url: Full link to a SofaScore match.

        Returns:
            Match id extracted from the URL.
        """
        if type(match_url) != str:
            raise InvalidStrType(match_url)

        match_id = match_url.split(':')[-1]
        return match_id

    def _ensure_session(self) -> cffi_requests.Session:
        if self._session is None:
            # SofaScore's WAF challenges curl_cffi's Chrome/Firefox TLS fingerprints
            # (403 {"code": 403, "reason": "challenge"}) but not its Safari one.
            # If this starts getting SofaScoreConnectionError everywhere, SofaScore
            # may have adjusted their WAF rules — try a different `impersonate`
            # target (see curl_cffi.requests.impersonate for the full list).
            self._session = cffi_requests.Session(impersonate='safari184')
        return self._session

    def sofascore_request(self, path: str) -> dict:
        """Make a request to SofaScore reusing a persistent HTTP session.

        Args:
            path: API path relative to the SofaScore base URL.

        Returns:
            Parsed JSON response as a dict.

        Raises:
            SofaScoreConnectionError: SofaScore didn't respond, or blocked
                the request (403/429 bot-detection challenge), whether the block came
                back as SofaScore's own JSON error body or as a non-JSON
                page from an upstream WAF/CDN.
        """
        session = self._ensure_session()
        url = f'{self.base_url}{path}'
        try:
            response = session.get(url, timeout=20)
        except cffi_requests.exceptions.RequestException as e:
            raise SofaScoreConnectionError(f'sin respuesta ({type(e).__name__})')

        if response.status_code in (403, 429):
            try:
                payload = response.json().get('error', response.status_code)
            except Exception:
                payload = f'HTTP {response.status_code}: {response.text[:200]!r}'
            raise SofaScoreConnectionError(payload)

        try:
            data = response.json()
        except ValueError:
            raise SofaScoreConnectionError(
                f'HTTP {response.status_code}, non-JSON body: {response.text[:200]!r}'
            )

        if isinstance(data.get('error'), dict) and data['error'].get('code') in (403, 429):
            raise SofaScoreConnectionError(data['error'])

        time.sleep(get_random_rate_sleep(0.5, 1.5))
        return data

    def _search(self, query: str, kind: str) -> list:
        """Search results of one kind ('players', 'teams' or 'events'), best match first."""
        query = quote(validate_search(query), safe='')
        results = self.sofascore_request(f'api/v1/search/{kind}?q={query}&page=0').get('results') or []
        return [result['entity'] for result in results]

    def search_player(self, name: str) -> pd.DataFrame:
        """Search football players by name.

        Args:
            name: Full or partial name. Example: 'Haaland'

        Returns:
            DataFrame with player_id, name, position, country, team_id and team_name,
            best match first, up to 20. Empty if nothing was found.
        """
        rows = []
        for player in self._search(name, 'players'):
            team = player.get('team') or {}
            # El buscador mezcla deportes
            if (team.get('sport') or {}).get('slug', 'football') != 'football':
                continue
            rows.append({
                'player_id': player['id'],
                'name': player['name'],
                'position': player.get('position'),
                'country': (player.get('country') or {}).get('name'),
                'team_id': team.get('id'),
                'team_name': team.get('name'),
            })
        df = pd.DataFrame(rows, columns=['player_id', 'name', 'position', 'country', 'team_id', 'team_name'])
        return df.astype({'team_id': 'Int64'})

    def search_team(self, name: str) -> pd.DataFrame:
        """Search football teams by name.

        Args:
            name: Full or partial name. Example: 'Lanus'

        Returns:
            DataFrame with team_id, name, country and gender, best match first, up to 20. Empty if nothing was found.
        """
        rows = [{
            'team_id': team['id'],
            'name': team['name'],
            'country': (team.get('country') or {}).get('name'),
            'gender': team.get('gender'),
        } for team in self._search(name, 'teams') if (team.get('sport') or {}).get('slug', 'football') == 'football']
        return pd.DataFrame(rows, columns=['team_id', 'name', 'country', 'gender'])

    def _parse_events(self, events: list) -> pd.DataFrame:
        """DataFrame of matches, with the match_url that the match methods need."""
        rows = []
        for event in events:
            tournament = event.get('tournament') or {}
            category = (tournament.get('uniqueTournament') or tournament).get('category') or tournament.get('category') or {}
            if (category.get('sport') or {}).get('slug', 'football') != 'football':
                continue
            rows.append({
                'match_id': event['id'],
                'date': event.get('startTimestamp'),
                'tournament': (tournament.get('uniqueTournament') or tournament).get('name'),
                'round': (event.get('roundInfo') or {}).get('name') or (event.get('roundInfo') or {}).get('round'),
                'status': (event.get('status') or {}).get('type'),
                'home_id': event['homeTeam']['id'],
                'home_name': event['homeTeam']['name'],
                'away_id': event['awayTeam']['id'],
                'away_name': event['awayTeam']['name'],
                'home_score': (event.get('homeScore') or {}).get('display'),
                'away_score': (event.get('awayScore') or {}).get('display'),
                'home_penalties': (event.get('homeScore') or {}).get('penalties'),
                'away_penalties': (event.get('awayScore') or {}).get('penalties'),
                'match_url': f"{self.base_url}football/match/{event.get('slug')}/{event.get('customId')}#id:{event['id']}",
            })
        df = pd.DataFrame(rows, columns=[
            'match_id', 'date', 'tournament', 'round', 'status', 'home_id', 'home_name', 'away_id', 'away_name',
            'home_score', 'away_score', 'home_penalties', 'away_penalties', 'match_url',
        ])
        df['date'] = pd.to_datetime(df['date'], unit='s', utc=True)
        return df.astype({column: 'Int64' for column in ('home_score', 'away_score', 'home_penalties', 'away_penalties')})

    def search_match(self, query: str) -> pd.DataFrame:
        """Search football matches by the name of one or both teams.

        Args:
            query: Team or teams. Example: 'Lanus' or 'Lanus Boca'

        Returns:
            DataFrame with match_id, date (UTC), tournament, status, teams, score and match_url,
            in SofaScore's order of relevance, up to 20 matches. Empty if nothing was found.
            A match decided on penalties shows only the score before them: use get_fixtures to get the shootout.
        """
        return self._parse_events(self._search(query, 'events')).drop(columns=['round', 'home_penalties', 'away_penalties'])

    def get_fixtures(self, league: str, season: str) -> pd.DataFrame:
        """Get all the matches of a league in a season, played or not. It takes about a second every 30 matches.

        Args:
            league: Possible leagues in get_available_leagues("Sofascore")
            season: Possible season in get_available_season_for_leagues("Sofascore", league)

        Returns:
            DataFrame with match_id, date (UTC), tournament, round, status, teams, score,
            penalty shootout and match_url.
            A rescheduled match can appear twice: SofaScore keeps the original one as 'postponed'.
        """
        league_id, season_id = self._get_league_season_ids(league, season)
        events = []
        for direction in ('last', 'next'):
            page, has_next = 0, True
            while has_next:
                data = self.sofascore_request(
                    f'api/v1/unique-tournament/{league_id}/season/{season_id}/events/{direction}/{page}'
                )
                # Sin partidos en esa dirección SofaScore responde un 404 en JSON
                events += data.get('events') or []
                has_next = data.get('hasNextPage', False)
                page += 1
        df = self._parse_events(events).drop_duplicates('match_id')
        return df.sort_values('date', ignore_index=True)

    def _get_league_season_ids(self, league: str, season: str) -> tuple:
        """Return (league_id, season_id), asking SofaScore when the season isn't in functions.py."""
        config = get_possible_leagues_for_page(league, None, 'Sofascore')[league]
        if season in config['seasons']:
            return config['id'], config['seasons'][season]
        data = self.sofascore_request(f"api/v1/unique-tournament/{config['id']}/seasons")
        available = {item['year']: item['id'] for item in data.get('seasons', [])}
        if season not in available:
            raise InvalidSeasonException(season, list(dict.fromkeys([*config['seasons'], *available])))
        return config['id'], available[season]

    def get_match_data(self, match_url: str) -> dict:
        """Get all general data from a match.

        Args:
            match_url: Full link to a SofaScore match.

        Returns:
            Raw JSON dict with match data.
        """
        match_id = self.get_match_id(match_url)
        data = self.sofascore_request(f'api/v1/event/{match_id}')
        time.sleep(get_random_rate_sleep(1.5, 2.5))
        return data

    def get_match_momentum(self, match_url: str) -> pd.DataFrame:
        """Get values of the momentum graph in SofaScore UI.

        Args:
            match_url: Full link to a SofaScore match.

        Returns:
            DataFrame with momentum graph points.
        """
        match_id = self.get_match_id(match_url)
        data = self.sofascore_request(f'api/v1/event/{match_id}/graph')

        try:
            points = data['graphPoints']
        except KeyError:
            raise MatchDoesntHaveInfo(match_url)

        return pd.DataFrame(points)

    def get_match_shotmap(self, match_url: str, save_csv: bool = False) -> pd.DataFrame:
        """Get a DataFrame with data of the shots of a match.

        Args:
            match_url: Full link to a SofaScore match.
            save_csv: Save the DataFrame to a csv. Defaults to False.

        Returns:
            DataFrame with all shot data shown in SofaScore UI,
            enriched with match_id, teamName and vs teamName.
        """
        match_id = self.get_match_id(match_url)

        data = self.sofascore_request(f'api/v1/event/{match_id}/shotmap')
        if 'shotmap' not in data:
            raise MatchDoesntHaveInfo(match_url)

        match_shots = pd.DataFrame(data['shotmap'])
        if save_csv:
            today = datetime.now().strftime('%Y-%m-%d')
            match_shots.to_csv(f'shots match - {match_id} - {today}.csv')

        players = match_shots['player'].apply(pd.Series)
        coordenates = match_shots['playerCoordinates'].apply(pd.Series)
        match_shots = pd.concat([match_shots.drop(columns=['player']), players], axis=1)
        match_shots = pd.concat([match_shots.drop(columns=['playerCoordinates']), coordenates], axis=1)
        match_shots['match_id'] = match_id

        event_data = self.sofascore_request(f'api/v1/event/{match_id}')
        home_name = (event_data.get('event') or {}).get('homeTeam', {}).get('name')
        away_name = (event_data.get('event') or {}).get('awayTeam', {}).get('name')
        home_id = (event_data.get('event') or {}).get('homeTeam', {}).get('id')
        away_id = (event_data.get('event') or {}).get('awayTeam', {}).get('id')
        tournament_name = (event_data.get('event') or {}).get('season', {}).get('name')
        season_year = (event_data.get('event') or {}).get('season', {}).get('year')

        if 'isHome' in match_shots.columns and home_name is not None and home_id is not None:
            match_shots['teamName'] = np.where(match_shots['isHome'], home_name, away_name)
            match_shots['vs teamName'] = np.where(match_shots['isHome'], away_name, home_name)
            match_shots['teamId'] = np.where(match_shots['isHome'], home_id, away_id)
            match_shots['vs teamId'] = np.where(match_shots['isHome'], away_id, home_id)
        if tournament_name is not None:
            match_shots['tournament'] = tournament_name
        if season_year is not None:
            match_shots['year'] = season_year

        return match_shots

    def get_positions(self, selected_positions: list) -> str:
        """Return the position filter string for scrape_league_stats().

        Args:
            selected_positions: List of positions to include.
                Options: 'Goalkeepers', 'Defenders', 'Midfielders', 'Forwards'.

        Returns:
            Tilde-separated position codes (e.g. 'G~D~M~F').
        """
        positions = {
            'Goalkeepers': 'G',
            'Defenders': 'D',
            'Midfielders': 'M',
            'Forwards': 'F'
        }
        abbreviations = [positions[position] for position in selected_positions]
        return '~'.join(abbreviations)

    def scrape_league_stats(
        self,
        league: str,
        season: str,
        save_csv: bool = False,
        accumulation: str = 'total',
        selected_positions: list = ['Goalkeepers', 'Defenders', 'Midfielders', 'Forwards']
    ) -> pd.DataFrame:
        """Get every player statistic available in league pages on SofaScore.

        Args:
            league: League name from get_available_leagues("Sofascore").
            season: Season from get_available_season_for_leagues("Sofascore", league).
            save_csv: Save the result to a CSV file. Defaults to False.
            accumulation: One of 'total', 'per90', 'perMatch'. Defaults to 'total'.
            selected_positions: Positions to include. Defaults to all positions.

        Returns:
            DataFrame with one row per player and all available stats as columns.

        Raises:
            LeagueDoesntHaveInfo: SofaScore has no player stats for that league and season.
        """
        league_id, season_id = self._get_league_season_ids(league, season)
        positions = self.get_positions(selected_positions)
        concatenated_fields = "%2C".join(self.league_stats_fields)

        offset = 0
        df = pd.DataFrame()
        for _ in range(0, 20):
            request_url = (
                f'api/v1/unique-tournament/{league_id}/season/{season_id}/statistics'
                f'?limit=100&order=-rating&offset={offset}'
                f'&accumulation={accumulation}'
                f'&fields={concatenated_fields}'
                f'&filters=position.in.{positions}'
            )
            data = self.sofascore_request(request_url)

            if not data.get('results'):
                break
            new_df = pd.DataFrame(data['results'])
            player_expanded = new_df.player.apply(pd.Series)
            new_df['id'] = player_expanded['id']
            new_df['player'] = player_expanded['name']
            team_expanded = new_df.team.apply(pd.Series)
            new_df['team_id'] = team_expanded['id']
            new_df['team'] = team_expanded['name']
            df = pd.concat([df, new_df])

            if data.get('page') == data.get('pages'):
                break
            offset += 100

        if df.empty:
            raise LeagueDoesntHaveInfo(league, season)

        if save_csv:
            df.to_csv(f'{league} {season} stats.csv')

        return df

    def get_players_match_stats(self, match_url: str) -> tuple[pd.DataFrame, pd.DataFrame]:
        """Get match stats for each player in a match.

        Args:
            match_url: Full link to a SofaScore match.

        Returns:
            Tuple of (home_df, away_df), one row per player with stats as columns.
        """
        match_id = self.get_match_id(match_url)
        home_name, away_name = self.get_team_names(match_url)

        response = self.sofascore_request(f'api/v1/event/{match_id}/lineups')

        names = {'home': home_name, 'away': away_name}
        dataframes = {}
        for team in names.keys():
            data = pd.DataFrame(response[team]['players'])
            try:
                columns_list = [
                    data['player'].apply(pd.Series), data['shirtNumber'],
                    data['jerseyNumber'], data['position'], data['substitute'],
                    data['statistics'].apply(pd.Series, dtype=object),
                    data['captain']
                ]
            except KeyError:
                raise MatchDoesntHaveInfo(match_url)

            df = pd.concat(columns_list, axis=1)
            df['team'] = names[team]
            dataframes[team] = df

        return dataframes['home'], dataframes['away']

    def get_team_names(self, match_url: str) -> tuple[str, str]:
        """Get the home and away team names for a match.

        Args:
            match_url: Full link to a SofaScore match.

        Returns:
            Tuple of (home_name, away_name).
        """
        data = self.get_match_data(match_url)

        try:
            home_team = data['event']['homeTeam']['name']
        except KeyError:
            raise MatchDoesntHaveInfo(match_url)

        away_team = data['event']['awayTeam']['name']
        return home_team, away_team

    def get_players_average_positions(self, match_url: str) -> tuple[pd.DataFrame, pd.DataFrame]:
        """Get average positions for each player in a match.

        Args:
            match_url: Full link to a SofaScore match.

        Returns:
            Tuple of (home_df, away_df) with averageX and averageY columns per player.
        """
        match_id = self.get_match_id(match_url)
        home_name, away_name = self.get_team_names(match_url)

        response = self.sofascore_request(f'api/v1/event/{match_id}/average-positions')

        names = {'home': home_name, 'away': away_name}
        dataframes = {}
        for team in names.keys():
            data = pd.DataFrame(response[team])
            df = pd.concat(
                [data['player'].apply(pd.Series), data.drop(columns=['player'])],
                axis=1
            )
            df['team'] = names[team]
            dataframes[team] = df

        return dataframes['home'], dataframes['away']

    def get_lineups(self, match_url: str) -> dict:
        """Get raw lineups JSON for a match.

        Args:
            match_url: Full link to a SofaScore match.

        Returns:
            Raw lineups dict with 'home' and 'away' keys.
        """
        match_id = self.get_match_id(match_url)
        return self.sofascore_request(f'api/v1/event/{match_id}/lineups')

    def get_player_ids(self, match_url: str) -> dict[str, int]:
        """Get all player IDs for a match.

        Args:
            match_url: Full link to a SofaScore match.

        Returns:
            Dict mapping player name to player ID.
        """
        response = self.get_lineups(match_url)

        player_ids = {}
        for team in ['home', 'away']:
            for item in response[team]['players']:
                player_data = item['player']
                player_ids[player_data['name']] = player_data['id']

        return player_ids

    def get_player_heatmap(self, match_url: str, player: str) -> pd.DataFrame:
        """Get x-y coordinates to create a player heatmap with kdeplot.

        Args:
            match_url: Full link to a SofaScore match.
            player: Exact player name as shown in SofaScore. Use get_player_ids() to look it up.

        Returns:
            DataFrame with x-y coordinates.
        """
        match_id = self.get_match_id(match_url)
        player_ids = self.get_player_ids(match_url)
        player_id = player_ids[player]

        data = self.sofascore_request(f'api/v1/event/{match_id}/player/{player_id}/heatmap')

        try:
            heatmap = pd.DataFrame(data['heatmap'])
        except KeyError:
            raise MatchDoesntHaveInfo(match_url)

        return heatmap

    def get_player_match_events(
        self,
        match_url: str,
        player: str,
        events: Optional[list | str] = None
    ) -> pd.DataFrame:
        """Get x-y coordinates for a player's in-match events.

        Args:
            match_url: Full link to a SofaScore match.
            player: Exact player name as shown in SofaScore. Use get_player_ids() to look it up.
            events: Which event categories to include.
                - None: ['passes', 'ball-carries', 'dribbles', 'defensive']
                - 'all': every available category in the response
                - list: specific categories e.g. ['passes', 'dribbles']

        Returns:
            DataFrame with x-y coordinates and a 'category' column.
        """
        match_id = self.get_match_id(match_url)
        player_ids = self.get_player_ids(match_url)
        player_id = player_ids[player]

        data = self.sofascore_request(f'api/v1/event/{match_id}/player/{player_id}/rating-breakdown')

        if 'error' in data:
            raise MatchDoesntHaveInfo(match_url)

        if events is None:
            categories = [k for k in ['passes', 'ball-carries', 'dribbles', 'defensive'] if k in data]
        elif events == 'all':
            categories = [k for k, v in data.items() if isinstance(v, list)]
        else:
            categories = [k for k in events if k in data]

        if not categories:
            return pd.DataFrame()

        df_player_events = pd.concat(
            [pd.json_normalize(data[k]).assign(category=k) for k in categories],
            ignore_index=True
        )

        df_player_events.rename(columns={
            'playerCoordinates.x': 'x',
            'playerCoordinates.y': 'y',
            'passEndCoordinates.x': 'end_x',
            'passEndCoordinates.y': 'end_y'
        }, inplace=True)

        cols = ['category'] + [c for c in df_player_events.columns if c != 'category']
        return df_player_events[cols]

    def get_player_season_heatmap(self, league: str, season: str, player_id: int) -> pd.DataFrame:
        """Get a player's season heatmap as shown on the SofaScore player page.

        Args:
            league: League name from get_available_leagues("Sofascore").
            season: Season from get_available_season_for_leagues("Sofascore", league).
            player_id: Numeric SofaScore player ID from the player's URL.

        Returns:
            DataFrame with x-y coordinate points.
        """
        league_id, season_id = self._get_league_season_ids(league, season)

        data = self.sofascore_request(
            f'api/v1/player/{player_id}/unique-tournament/{league_id}/season/{season_id}/heatmap/overall'
        )

        try:
            season_heatmap = pd.DataFrame(data['points'])
        except KeyError:
            raise PlayerDoesntHaveInfo(player_id)

        return season_heatmap
