import json
import logging
import re
import time
from urllib.parse import quote
import numpy as np
import pandas as pd
from curl_cffi import requests as cffi_requests
from .functions import get_possible_leagues_for_page, validate_search
from .exceptions import (
    InvalidStat, InvalidSeasonException, MatchDoesntHaveInfo, PlayerDoesntHaveInfo,
    FotMobConnectionError, FotMobParseError, FotMobTimeoutError, FotMobSeasonNotAvailable,
)

logger = logging.getLogger(__name__)


class _FotMobResponse:
    """
    Thin wrapper around a parsed dict that exposes a .json() method.
    Keeps all internal callers backward-compatible without changes.
    """
    def __init__(self, data: dict):
        self._data = data

    def json(self):
        return self._data


class FotMob:
    """
    Datos de FotMob, sin browser.

    La API interna (/api/data/...) exige Turnstile y una firma propia del sitio, así que
    no se usa. Los mismos datos vienen embebidos en el HTML de las páginas públicas
    (<script id="__NEXT_DATA__">), y las stats de temporada en data.fotmob.com.
    """

    def __init__(self, request_delay: float = 1.0):
        self.player_possible_stats = [
            'goals',
            'goal_assist',
            '_goals_and_goal_assist',
            'rating',
            'goals_per_90',
            'expected_goals',
            'expected_goals_per_90',
            'expected_goalsontarget',
            'ontarget_scoring_att',
            'total_scoring_att',
            'accurate_pass',
            'big_chance_created',
            'total_att_assist',
            'accurate_long_balls',
            'expected_assists',
            'expected_assists_per_90',
            '_expected_goals_and_expected_assists_per_90',
            'won_contest',
            'big_chance_missed',
            'penalty_won',
            'won_tackle',
            'interception',
            'effective_clearance',
            'outfielder_block',
            'penalty_conceded',
            'poss_won_att_3rd',
            'clean_sheet',
            '_save_percentage',
            'saves',
            '_goals_prevented',
            'goals_conceded',
            'fouls',
            'yellow_card',
            'red_card',
        ]

        self.team_possible_stats = [
            'rating_team',
            'goals_team_match',
            'goals_conceded_team_match',
            'possession_percentage_team',
            'clean_sheet_team',
            'expected_goals_team',
            'ontarget_scoring_att_team',
            'big_chance_team',
            'big_chance_missed_team',
            'accurate_pass_team',
            'accurate_long_balls_team',
            'accurate_cross_team',
            'penalty_won_team',
            'touches_in_opp_box_team',
            'corner_taken_team',
            'expected_goals_conceded_team',
            'interception_team',
            'won_tackle_team',
            'effective_clearance_team',
            'poss_won_att_3rd_team',
            'penalty_conceded_team',
            'saves_team',
            'fk_foul_lost_team',
            'total_yel_card_team',
            'total_red_card_team',
        ]

        self.request_delay = request_delay
        self._FETCH_TIMEOUT = 30   # seconds per request
        self._session = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self):
        """Cierra la sesión HTTP."""
        if self._session is not None:
            self._session.close()
            self._session = None

    # ─── Requests ─────────────────────────────────────────────────────────────

    def _get(self, url):
        """GET con sesión persistente. Devuelve la respuesta, también si es un 404."""
        if self._session is None:
            self._session = cffi_requests.Session(impersonate='safari184')
        try:
            response = self._session.get(url, timeout=self._FETCH_TIMEOUT)
        except cffi_requests.exceptions.Timeout:
            raise FotMobTimeoutError(url)
        except cffi_requests.exceptions.RequestException as e:
            raise FotMobConnectionError('sin respuesta', str(e))
        time.sleep(self.request_delay)
        if response.status_code not in (200, 404):
            raise FotMobConnectionError(response.status_code, response.text[:200])
        return response

    def _get_page_props(self, path):
        """Datos embebidos en una página de FotMob. None si la página no existe."""
        response = self._get(f'https://www.fotmob.com{path}')
        if response.status_code == 404:
            return None
        match = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', response.text, re.DOTALL)
        if not match:
            raise FotMobParseError(response.text[:500])
        return json.loads(match.group(1))['props']['pageProps']

    # ─── Búsqueda ─────────────────────────────────────────────────────────────

    def _search(self, query, group):
        """Opciones del buscador de FotMob para un grupo ('squadMemberSuggest' o 'teamSuggest')."""
        term = quote(validate_search(query), safe='')
        response = self._get(f'https://apigw.fotmob.com/searchapi/suggest?term={term}&lang=es&hits=50')
        if response.status_code == 404:
            raise FotMobConnectionError(404, 'buscador')
        try:
            data = response.json()
        except ValueError:
            raise FotMobParseError(response.text[:500])
        return [option for item in data.get(group) or [] for option in item['options']]

    def search_player(self, name):
        """Search players by name, to get the id that the player methods need.

        Args:
            name (str): Full or partial name. Example: 'Haaland'

        Returns:
            df: DataFrame with player_id, name, team_id and team_name, best match first, up to 50. Empty if nothing was found.
        """
        rows = [{
            'player_id': int(option['payload']['id']),
            'name': option['text'].split('|')[0],
            'team_id': option['payload'].get('teamId'),
            'team_name': option['payload'].get('teamName') or None,
        } for option in self._search(name, 'squadMemberSuggest') if not option['payload'].get('isCoach')]
        df = pd.DataFrame(rows, columns=['player_id', 'name', 'team_id', 'team_name'])
        return df.astype({'team_id': 'Int64'})

    def search_team(self, name):
        """Search teams by name.

        Args:
            name (str): Full or partial name. Example: 'Lanus'

        Returns:
            df: DataFrame with team_id, name, league_id and league_name, best match first, up to 50. Empty if nothing was found.
        """
        rows = [{
            'team_id': int(option['payload']['id']),
            'name': option['text'].split('|')[0],
            'league_id': option['payload'].get('leagueId') or None,  # 0 en selecciones
            'league_name': option['payload'].get('leagueName') or None,
        } for option in self._search(name, 'teamSuggest')]
        df = pd.DataFrame(rows, columns=['team_id', 'name', 'league_id', 'league_name'])
        return df.astype({'league_id': 'Int64'})

    # ─── Ligas y temporadas ───────────────────────────────────────────────────

    @staticmethod
    def _normalize_season(season):
        """Lleva '25/26' a '2025/2026' y '2025-Clausura' a '2025 - Clausura', como las nombra FotMob."""
        short = re.fullmatch(r'(\d{2})/(\d{2})', season)
        if short:
            return f'20{short.group(1)}/20{short.group(2)}'
        return re.sub(r'^(\d{4})\s*-\s*(\D.*)$', r'\1 - \2', season)

    def _get_league_page(self, league_id, season, warn=True):
        """Página de una liga en una temporada. Si la temporada no existe, levanta InvalidSeasonException."""
        name = self._normalize_season(season)
        props = self._get_page_props(f'/leagues/{league_id}/table/x?season={quote(name, safe="")}')
        if props is None:
            raise FotMobConnectionError(404, f'liga {league_id}')
        available = props.get('allAvailableSeasons') or []
        if (league_id, name) == (50, '2021'):
            # La Euro que se jugó en 2021 figura como 2020 en FotMob
            name = '2020'
            props = self._get_page_props(f'/leagues/{league_id}/table/x?season={name}')
        if name not in available:
            # Un año solo ('2025') en una liga de torneos cortos es el último de ese año
            name = next((s for s in available if s.startswith(f'{name} - ')), None)
            if name is None:
                raise InvalidSeasonException(season, available)
            if warn:
                logger.warning('[FotMob] La temporada %s está dividida en torneos, se usa "%s".', season, name)
            props = self._get_page_props(f'/leagues/{league_id}/table/x?season={quote(name, safe="")}')
        # FotMob devuelve la temporada actual, sin avisar, si no reconoce la pedida
        if props['details']['selectedSeason'] != name:
            raise InvalidSeasonException(season, available)
        return props

    def _get_stats_season(self, league, season, stat):
        """Stats de todos los jugadores o equipos de una liga en una temporada."""
        config = get_possible_leagues_for_page(league, None, 'Fotmob')[league]
        name = self._normalize_season(season)
        year, _, stage = name.partition(' - ')
        season_id = (config['seasons'] or {}).get(season)
        if season_id is None:
            # Temporada no cargada en functions.py: se busca el id en FotMob
            links = ((self._get_league_page(config['id'], season).get('stats') or {}).get('seasonStatLinks')) or []
            link = next((
                item for item in links
                if item['Name'] == year and (not stage or f'/{stage}/' in item['RelativePath'])
            ), None)
            if link is None:
                raise InvalidSeasonException(season, sorted({item['Name'] for item in links}, reverse=True))
            season_id = f"{link['TournamentId']}-{stage}" if stage else link['TournamentId']

        season_path = str(season_id).replace('-', '/')
        response = self._get(f'https://data.fotmob.com/stats/{config["id"]}/season/{season_path}/{stat}.json')
        if response.status_code == 404:
            raise InvalidSeasonException(season, f'con la stat {stat} publicada')
        rows = response.json()['TopLists'][0]['StatList']
        return pd.DataFrame([{
            'id': row['ParticiantId'] or row['TeamId'],
            'name': row['ParticipantName'],
            'teamId': row['TeamId'],
            'teamName': row.get('TeamName') or row['ParticipantName'],
            'rank': row['Rank'],
            'stat': stat,
            'value': row['StatValue'],
            'substat_value': row['SubStatValue'],
            'matches': row['MatchesPlayed'],
            'minutes': row['MinutesPlayed'],
            'country': row.get('ParticipantCountryCode'),
        } for row in rows])

    def get_fixtures(self, league, season):
        """Get all the matches of a league in a season, played or not, with the id that the match methods need.

        Args:
            league (str): Possible leagues in get_available_leagues("Fotmob")
            season (str): Possible season in get_available_season_for_leagues("Fotmob", league)

        Returns:
            df: DataFrame with match_id, season, date (UTC), round, status, home/away id, name and score, and decided_by.
                If the season is split in tournaments ('2026') it has the matches of all of them.
                status is 'finished', 'inprogress', 'notstarted', 'postponed' or 'canceled'.
                decided_by is 'FT', 'AET' (extra time), 'Pen' (penalties, not included in the score) or
                'AW' (awarded: the score is not the one on the pitch).
        """
        league_id = get_possible_leagues_for_page(league, None, 'Fotmob')[league]['id']
        pages = [self._get_league_page(league_id, season, warn=False)]
        selected = pages[0]['details']['selectedSeason']
        year, _, stage = selected.partition(' - ')
        if stage and self._normalize_season(season) == year:
            pages += [
                self._get_league_page(league_id, other)
                for other in pages[0]['allAvailableSeasons'] if other.startswith(f'{year} - ') and other != selected
            ]
        matches = [
            (page['details']['selectedSeason'], match)
            for page in pages for match in (page.get('fixtures') or {}).get('allMatches') or []
        ]

        rows = []
        for season_name, match in matches:
            status = match['status']
            reason = status.get('reason') or {}
            state = next((
                label for key, label in (('cancelled', 'canceled'), ('finished', 'finished'), ('started', 'inprogress'))
                if status.get(key)
            ), 'notstarted')
            if state == 'canceled' and 'postponed' in (reason.get('longKey') or '').lower():
                state = 'postponed'
            score = re.fullmatch(r'(\d+) - (\d+)', status.get('scoreStr') or '')
            rows.append({
                'match_id': int(match['id']),
                'season': season_name,
                'date': status.get('utcTime'),
                'round': match.get('roundName') or match.get('round'),
                'status': state,
                'home_id': int(match['home']['id']),
                'home_name': match['home']['name'],
                'away_id': int(match['away']['id']),
                'away_name': match['away']['name'],
                'home_score': int(score.group(1)) if score else None,
                'away_score': int(score.group(2)) if score else None,
                'decided_by': reason.get('short') if state == 'finished' else None,
            })
        df = pd.DataFrame(rows, columns=[
            'match_id', 'season', 'date', 'round', 'status', 'home_id', 'home_name', 'away_id', 'away_name',
            'home_score', 'away_score', 'decided_by',
        ])
        df['date'] = pd.to_datetime(df['date'], utc=True, format='ISO8601')
        df = df.astype({'home_score': 'Int64', 'away_score': 'Int64'})
        return df.drop_duplicates('match_id').sort_values('date', ignore_index=True)

    def get_season_tables(self, league, season, table='all'):
        """Get standing tables from a list of possible ones from a certain season in a league.

        Args:
            league (str): Possible leagues in get_available_leagues("Fotmob")
            season (str): Possible season in get_available_season_for_leagues("Fotmob", league)
            table (str, optional): Type of table shown in FotMob UI: 'all', 'home', 'away', 'form' or 'xg'. Defaults to 'all'.

        Returns:
            table_df: DataFrame with the table/s.
        """
        league_id = get_possible_leagues_for_page(league, None, 'Fotmob')[league]['id']
        data = self._get_league_page(league_id, season)['table'][0]['data']
        if 'table' in data:
            tables = data['table']
            if table not in tables:
                raise InvalidStat('table', table, list(tables))
            table_df = pd.DataFrame(tables[table])
        else:
            table_df = data['tables']
            logger.warning(
                'This response has a list of two values, because the tables are split. '
                'If you save the list in a variable and then do variable[0]["table"] you will have all of the tables\n'
                'Then just select one ["all", "home", "away", "form", "xg"] that exists and put it inside a pd.DataFrame()\n'
                'Something like pd.DataFrame(variable[0]["table"]["all"])'
            )
        return table_df

    def request_match_details(self, match_id):
        """Get match details with a request.

        Args:
            match_id (str): Id of a certain match, could be found in the URL.

        Returns:
            _FotMobResponse: Object with .json() returning the full match details dict.
        """
        data = self._get_page_props(f'/match/{match_id}')
        if data is None:
            raise MatchDoesntHaveInfo(match_id)
        return _FotMobResponse(data)

    def get_players_stats_season(self, league, season, stat):
        """Get players stats for a certain season and league. Possible stats are player_possible_stats.

        Args:
            league (str): Possible leagues in get_available_leagues("Fotmob")
            season (str): Possible season in get_available_season_for_leagues("Fotmob", league)
            stat (str): Value inside player_possible_stats

        Raises:
            InvalidStat: Raised when the input of stat is not inside the possible list values.

        Returns:
            df: DataFrame with the values and player names for that stat.
        """
        if stat not in self.player_possible_stats:
            raise InvalidStat('stat', stat, self.player_possible_stats)
        return self._get_stats_season(league, season, stat)

    def get_teams_stats_season(self, league, season, stat):
        """Get teams stats for a certain season and league. Possible stats are team_possible_stats.

        Args:
            league (str): Possible leagues in get_available_leagues("Fotmob")
            season (str): Possible season in get_available_season_for_leagues("Fotmob", league)
            stat (str): Value inside team_possible_stats

        Raises:
            InvalidStat: Raised when the input of stat is not inside the possible list values.

        Returns:
            df: DataFrame with stat values for teams in a league and season.
        """
        if stat not in self.team_possible_stats:
            raise InvalidStat('stat', stat, self.team_possible_stats)
        return self._get_stats_season(league, season, stat)

    def get_match_shotmap(self, match_id):
        """Scrape a match shotmap, if it has one.

        Args:
            match_id (str): Id of a FotMob match, could be found in the URL.
                            Example: https://www.fotmob.com/es/matches/boca-juniors-vs-newells-old-boys/3ef4me#4393680
                            4393680 is the match_id.

        Raises:
            MatchDoesntHaveInfo: Raised when the match associated with the match_id doesn't have a shotmap.

        Returns:
            shotmap: DataFrame with the data for all the shots shown in the FotMob UI.
        """
        response = self.request_match_details(match_id)
        data = response.json()

        df_shotmap = pd.DataFrame(data.get('content', {}).get('shotmap', {}).get('shots', []))
        if df_shotmap.empty:
            raise MatchDoesntHaveInfo(match_id)
        ongoalshot = df_shotmap['onGoalShot'].apply(pd.Series).rename(columns={'x': 'goalMouthY', 'y': 'goalMouthZ'})
        shotmap = pd.concat([df_shotmap, ongoalshot], axis=1).drop(columns=['onGoalShot'])

        general = data.get('general', {}) or {}
        home = general.get('homeTeam', {}) or {}
        away = general.get('awayTeam', {}) or {}
        team1, id_team1 = home.get('name'), home.get('id')
        team2, id_team2 = away.get('name'), away.get('id')

        if 'teamId' in shotmap.columns and id_team1 is not None:
            shotmap['teamName'] = np.where(shotmap['teamId'] == id_team1, team1, team2)
            shotmap['vs teamName'] = np.where(shotmap['teamId'] == id_team1, team2, team1)

        # FotMob no informa el arquero en todos los partidos
        shotmap['keeperName'] = None
        players = (data.get('content', {}) or {}).get('playerStats') or {}
        if players and 'keeperId' in shotmap.columns:
            keeper_id_to_name = {
                int(k): v.get('name')
                for k, v in players.items()
                if isinstance(v, dict)
            }
            shotmap['keeperName'] = shotmap['keeperId'].apply(
                lambda x: keeper_id_to_name.get(int(x)) if pd.notna(x) else None
            )

        shotmap['match_id'] = match_id
        shotmap['liga'] = general.get('leagueName')
        shotmap['fecha'] = general.get('leagueRoundName')
        match_date_raw = general.get('matchTimeUTCDate')
        shotmap['dia_partido'] = match_date_raw.split('T')[0] if match_date_raw else None

        return shotmap

    def get_team_colors(self, match_id):
        """Get team colors as FotMob UI uses.

        Args:
            match_id (str): Id of a FotMob match, could be found in the URL.
                            Example: https://www.fotmob.com/es/matches/boca-juniors-vs-newells-old-boys/3ef4me#4393680
                            4393680 is the match_id.

        Returns:
            home_color, away_color: strings with hex codes.
        """
        response = self.request_match_details(match_id)
        colors = response.json()['general']['teamColors']
        home_color = colors['darkMode']['home']
        away_color = colors['darkMode']['away']

        if home_color.lower() == '#ffffff':
            home_color = colors['lightMode']['home']
        if away_color.lower() == '#ffffff':
            away_color = colors['lightMode']['away']
        return home_color, away_color

    def get_general_match_stats(self, match_id):
        """Get general match stats for a certain match (shots, passes, duels won for the teams).

        Args:
            match_id (str): Id of a FotMob match, could be found in the URL.
                            Example: https://www.fotmob.com/es/matches/boca-juniors-vs-newells-old-boys/3ef4me#4393680
                            4393680 is the match_id.

        Returns:
            total_df: DataFrame with the stats of the teams for a certain match.
        """
        response = self.request_match_details(match_id)
        total_df = pd.DataFrame()
        stats_df = response.json()['content']['stats']['Periods']['All']['stats']
        for item in stats_df:
            total_df = pd.concat([pd.DataFrame(item['stats']), total_df])
        total_df = pd.concat(
            [total_df, total_df.stats.apply(pd.Series).rename(columns={0: 'home', 1: 'away'})],
            axis=1,
        ).drop(columns=['stats']).dropna(subset=['home', 'away'])
        return total_df

    # ─── Jugadores ────────────────────────────────────────────────────────────

    def get_player_data(self, player_id):
        """Scrape a player data.

        Args:
            player_id (str): FotMob Id of a player. Could be found in the URL of a specific player.
                             Example: https://www.fotmob.com/es/players/727095/ignacio-ramirez
                             727095 is the player_id.

        Returns:
            dict: JSON with the data available of a player.
        """
        props = self._get_page_props(f'/players/{player_id}')
        if not props or not props.get('data'):
            raise PlayerDoesntHaveInfo(player_id)
        return props['data']

    def _find_player_season(self, data, season, competition):
        """Busca temporada y competición por posición en el dropdown ('0', '0') o por nombre."""
        seasons = data.get('statSeasons') or []
        if not seasons:
            raise PlayerDoesntHaveInfo(data.get('id'))

        def pick(options, key, wanted):
            wanted = str(wanted)
            if wanted.isdigit() and len(wanted) < 4:
                return options[int(wanted)] if int(wanted) < len(options) else None
            return next((o for o in options if o[key].lower() == wanted.lower()), None)

        found = pick(seasons, 'seasonName', self._normalize_season(str(season)))
        if found is None:
            raise InvalidSeasonException(season, [s['seasonName'] for s in seasons])
        tournament = pick(found['tournaments'], 'name', competition)
        if tournament is None:
            raise InvalidStat('competition_index', competition, [t['name'] for t in found['tournaments']])
        is_latest = tournament['entryId'] == seasons[0]['tournaments'][0]['entryId']
        return found['seasonName'], tournament, is_latest

    def get_player_season_stats(self, season_index, competition_index, player_id):
        """Scrape a player stats from his latest season and main competition, if they have one.

        FotMob only publishes the stats of the latest one ("0", "0"). For older seasons,
        get_player_shotmap() is available.

        Args:
            season_index (str): Position of the season in the dropdown on FotMob UI, or its name ("2026/2027").
            competition_index (str): Position of the competition in that season, or its name ("Premier League").
            player_id (str): FotMob Id of a player. Could be found in the URL of a specific player.
                             Example: https://www.fotmob.com/es/players/727095/ignacio-ramirez
                             727095 is the player_id.

        Returns:
            dict: JSON with the data for all the stats shown in the FotMob UI.
        """
        data = self.get_player_data(player_id)
        season, tournament, is_latest = self._find_player_season(data, season_index, competition_index)
        if not is_latest:
            raise FotMobSeasonNotAvailable(season, tournament['name'])
        if not data.get('firstSeasonStats'):
            raise PlayerDoesntHaveInfo(player_id)
        return data['firstSeasonStats']

    def get_player_shotmap(self, season_index, competition_index, player_id):
        """Scrape a player shotmap from a certain league and season, if they have one.

        The latest season and competition ("0", "0") takes one request. The others are built
        match by match, so they take a couple of seconds per match of the team.

        Args:
            season_index (str): Position of the season in the dropdown on FotMob UI, or its name ("2025/2026").
            competition_index (str): Position of the competition in that season, or its name ("Premier League").
            player_id (str): FotMob Id of a player. Could be found in the URL of a specific player.
                             Example: https://www.fotmob.com/es/players/727095/ignacio-ramirez
                             727095 is the player_id.

        Returns:
            shotmap: DataFrame with the data for all the shots shown in the FotMob UI.
        """
        data = self.get_player_data(player_id)
        season, tournament, is_latest = self._find_player_season(data, season_index, competition_index)
        if is_latest:
            shots = (data.get('firstSeasonStats') or {}).get('shotmap') or []
        else:
            shots = self._build_player_shotmap(data, season, tournament['tournamentId'])
        if not shots:
            raise PlayerDoesntHaveInfo(player_id)
        return pd.DataFrame(shots)

    def _build_player_shotmap(self, data, season, league_id):
        """Junta los tiros de un jugador en una temporada desde la página de cada partido."""
        career = ((data.get('careerHistory') or {}).get('careerItems') or {}).values()
        teams = {
            entry['teamId']
            for group in career for entry in group.get('seasonEntries') or []
            for stats in entry.get('tournamentStats') or []
            if stats.get('leagueId') == league_id and stats.get('seasonName') == season
        }
        fixtures = (self._get_league_page(league_id, season).get('fixtures') or {}).get('allMatches') or []
        matches = [
            match for match in fixtures
            if match['status'].get('finished') and teams & {int(match['home']['id']), int(match['away']['id'])}
        ]
        logger.warning('[FotMob] Armando el mapa de tiros con %s partidos, puede tardar...', len(matches))

        shots = []
        for match in matches:
            details = self.request_match_details(match['id']).json()
            match_shots = ((details.get('content') or {}).get('shotmap') or {}).get('shots') or []
            home, away = match['home'], match['away']
            shots += [{
                **shot,
                'homeTeamId': int(home['id']), 'homeTeamName': home['name'],
                'awayTeamId': int(away['id']), 'awayTeamName': away['name'],
                'matchId': int(match['id']), 'matchDate': match['status'].get('utcTime'),
            } for shot in match_shots if shot.get('playerId') == int(data['id'])]
        return shots

    def get_player_percentiles(self, season_index, competition_index, player_id):
        """Scrape a player percentiles from his latest season and main competition, if they have one.

        Args:
            season_index (str): Position of the season in the dropdown on FotMob UI, or its name ("2026/2027").
            competition_index (str): Position of the competition in that season, or its name ("Premier League").
            player_id (str): FotMob Id of a player. Could be found in the URL of a specific player.
                             Example: https://www.fotmob.com/es/players/727095/ignacio-ramirez
                             727095 is the player_id.

        Returns:
            df_percentiles: DataFrame with the data for all the percentiles shown in the FotMob UI.
        """
        stats = self.get_player_season_stats(season_index, competition_index, player_id).get('statsSection')
        if not stats:
            raise PlayerDoesntHaveInfo(player_id)
        return pd.json_normalize([item for group in stats['items'] for item in group['items']])
