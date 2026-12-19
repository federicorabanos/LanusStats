import warnings
warnings.filterwarnings("ignore")
from bs4 import BeautifulSoup, Comment
import pandas as pd
from datetime import datetime
import time
import numpy as np
import asyncio
from io import StringIO
import json
import re
import atexit
from concurrent.futures import ThreadPoolExecutor
from .functions import get_possible_leagues_for_page, possible_stats_exception
from .exceptions import FbrefConnectionError, PlayerDoesntHaveInfo, MatchDoesntHaveInfo

if '_HTML_FETCH_EXECUTOR' not in globals():
    _HTML_FETCH_EXECUTOR = ThreadPoolExecutor(max_workers=2)
    atexit.register(_HTML_FETCH_EXECUTOR.shutdown, wait=False)

_PAGE_READY_TIMEOUT = 20
_PAGE_READY_POLL_INTERVAL = 0.4
_CACHE_SECONDS = 600

# FBRef no usa el mismo nombre en la URL y en el id de la tabla para todas las stats
_TABLE_ID_BY_STAT = {
    'stats': 'standard',
    'keepers': 'keeper',
    'keepersadv': 'keeper_adv',
    'playingtime': 'playing_time',
}

def _script_value(result):
    """pydoll devuelve el resultado de un script envuelto en el dict de la respuesta de Chrome."""
    if isinstance(result, dict):
        return result.get('result', {}).get('result', {}).get('value')
    return result

class Fbref:

    ##############################################
    def __init__(self):
        self._html_cache = {}
        self.possible_stats = [
            'stats',
            'keepers',
            'keepersadv',
            'shooting',
            'passing',
            'passing_types',
            'gca',
            'defense',
            'possession',
            'playingtime',
            'misc'
        ]

    ##############################################
        
    def _read_tables_by_id(self, path, id_pattern):
        """Return the tables whose HTML id matches id_pattern (FBRef changes their order)."""
        soup = BeautifulSoup(self.fbref_request(path), 'html.parser')
        tables = soup.find_all('table', id=re.compile(id_pattern))
        if not tables:
            for comment in soup.find_all(string=lambda text: isinstance(text, Comment)):
                if '<table' in comment:
                    tables += BeautifulSoup(comment, 'html.parser').find_all('table', id=re.compile(id_pattern))
        return [pd.read_html(StringIO(str(table)))[0] for table in tables]

    def get_teams_season_stats(self, stat, league, season=None, save_csv=False, stats_vs=False, change_columns_names=False, add_page_name=False):
        """Gets you a table of the stats for the teams in a certain league.

        Args:
            stat (str): Stat available for that league in Fbref
            league (str): Possible leagues in get_available_leagues("Fbref")
            season (str, optional): String showing the season for the data to be extracted. Defaults to None.
            save_excel (bool, optional): If true it save an excel file. Defaults to False.
            stats_vs (bool, optional): If true it gives you the VS stats of that table. Defaults to False.
            change_columns_names (bool, optional): If you would like to change the columns names. Defaults to False.
            add_page_name (bool, optional): It add the stat name to the columns. Defaults to False.

        Returns:
            data: DataFrame with the data of the stats of the teams.
        """
        
        print("Starting to scrape teams data from Fbref...")
        possible_stats_exception(self.possible_stats, stat)
        leagues = get_possible_leagues_for_page(league, season, 'Fbref')
        
        if league == 'Big 5 European Leagues' and season is None:
            path = f'https://fbref.com/en/comps/{leagues[league]["id"]}/{stat}/squads/{leagues[league]["slug"]}-Stats'
        elif league == 'Big 5 European Leagues' and season is not None:
            path = f'https://fbref.com/en/comps/{leagues[league]["id"]}/{season}/{stat}/squads/{season}/{leagues[league]["slug"]}-Stats'
        elif season is not None:
            path = f'https://fbref.com/en/comps/{leagues[league]["id"]}/{season}/{stat}/{season}/{leagues[league]["slug"]}-Stats'
        else:
            path = f'https://fbref.com/en/comps/{leagues[league]["id"]}/{stat}/{leagues[league]["slug"]}-Stats'
        
        html_content = self.fbref_request(path)
        soup = BeautifulSoup(html_content, 'html.parser')

        df = pd.DataFrame()
        base_table_id = f"stats_squads_{_TABLE_ID_BY_STAT.get(stat, stat)}"
        preferred_ids = [
            f"{base_table_id}_{'against' if stats_vs else 'for'}",
            base_table_id,
        ]

        for table_id in preferred_ids:
            df = self._build_dataframe_from_soup(soup, table_id=table_id)
            if not df.empty:
                break
        if df.empty:
            df = self._build_dataframe_from_soup(soup)
        if df.empty:
            return df

        df = df.map(self._fix_encoding)

        if change_columns_names:
            df.columns = [
                '_'.join(part.strip().replace(' ', '') for part in col.split())
                if isinstance(col, str) else col
                for col in df.columns
            ]

        if add_page_name:
            df.columns = [f'{stat}_' + col if col else col for col in df.columns]

        if save_csv:
            today = datetime.now().strftime('%Y-%m-%d')
            df.to_csv(f'{league} - {stat} - {today}.csv', index=False)
        return df

    def get_vs_and_teams_season_stats(self, stat, league, season=None, save_excel=False, change_columns_names=False, add_page_name=False):
        """Get For and VS Stats for a team in a season. The two tables show in any stat for any team in a league.

        Args:
            stat (str): Stat available for that league in Fbref
            league (str): Possible leagues in get_available_leagues("Fbref")
            season (str, optional): String showing the season for the data to be extracted. Defaults to None.
            save_excel (bool, optional): If true it save an excel file. Defaults to False.
            change_columns_names (bool, optional): If you would like to change the columns names. Defaults to False.
            add_page_name (bool, optional): It add the stat name to the columns. Defaults to False.

        Returns:
            df: DataFrame with the stat/stats for that team
            df_vs: DataFrame with the stat/stats against that team
        """
        df = self.get_teams_season_stats(stat, league, season, False, False, change_columns_names, add_page_name)
        df_vs = self.get_teams_season_stats(stat, league, season, False, True, change_columns_names, add_page_name)

        if save_excel:
            path = f'{league} - {stat} vs stats teams.xlsx'
            writer = pd.ExcelWriter(path, engine='xlsxwriter')
            df.to_excel(writer, sheet_name='Stats')
            df_vs.to_excel(writer, sheet_name='VS Stats')
            writer.close()

        return df, df_vs
    
    def concatenate_teams_df(self, df, df_vs, axis=1):
        df_total = pd.concat([df, df_vs], axis=axis)
    
        return df_total
        
    def get_all_teams_season_stats(self, league, season, save_csv=False, stats_vs=False, change_columns_names=False, add_page_name=False):
        
        today = datetime.now().strftime('%Y-%m-%d')
        data = pd.DataFrame()
        for stat in self.possible_stats:
            placeholder = self.get_teams_season_stats(f'{stat}',league, season, False, stats_vs, change_columns_names, add_page_name)
            data = pd.concat([data, placeholder], axis=1)
        
        if save_csv and stats_vs:
            data.to_csv(f'{league} - {stat} - team vs stats - {today}.csv')
        elif save_csv: 
            data.to_csv(f'{league} - {stat} - team stats - {today}.csv')

        return data

    def get_table(self, soup):
        return soup.find_all('table')[0]

    def parse_row(self, row):
        """Extract all <td> values from a player row."""
        cols = row.find_all('td')
        cols = [ele.text.strip() for ele in cols]
        return cols

    def _parse_team_row(self, row):
        """Return a row as [Squad, ...stats...] including squad name from the header."""
        th = row.find('th', attrs={'data-stat': 'squad'}) or row.find('th', scope='row')
        if th:
            squad = th.get_text(strip=True)
        else:
            header = row.find('th')
            squad = header.get_text(strip=True) if header else ''

        cols = [ele.get_text(strip=True) for ele in row.find_all('td')]
        parsed = [squad] + cols
        return parsed if any(parsed) else None

    def _collect_headings(self, table):
        """Collect column headings from <thead>, skipping helper headers."""
        source = table.find('thead') or table
        headings = []
        for th in source.find_all('th'):
            if 'over_header' in th.get('class', []):
                continue
            scope = th.get('scope')
            if scope and scope not in {'col', 'colgroup'}:
                continue
            text = th.get_text(strip=True)
            if text:
                headings.append(text)
        if headings and (headings[0] == '' or headings[0].isdigit()):
            headings = headings[1:]
        return headings

    def _extract_tables(self, soup):
        """Return the soup/tables tuple, falling back to HTML comments if needed."""
        direct_tables = soup.find_all('table')
        if direct_tables:
            return soup, direct_tables
        for comment in soup.find_all(string=lambda text: isinstance(text, Comment)):
            extracted = BeautifulSoup(comment, 'html.parser')
            comment_tables = extracted.find_all('table')
            if comment_tables:
                return extracted, comment_tables
        return soup, []

    def _find_table_by_id(self, soup, table_id):
        """Find a table by id, also looking inside HTML comments (FBRef hides some there)."""
        table = soup.find('table', id=table_id)
        if table:
            return table
        for comment in soup.find_all(string=lambda text: isinstance(text, Comment)):
            if f'id="{table_id}"' in comment:
                return BeautifulSoup(comment, 'html.parser').find('table', id=table_id)
        return None

    def _build_dataframe_from_soup(self, soup, table_id=None):
        """Build a DataFrame from a soup, optionally targeting a specific table id."""
        target_table = None
        working_soup, tables = self._extract_tables(soup)

        if table_id:
            target_table = working_soup.find('table', id=table_id)
            if not target_table:
                for comment in soup.find_all(string=lambda text: isinstance(text, Comment)):
                    extracted = BeautifulSoup(comment, 'html.parser')
                    target_table = extracted.find('table', id=table_id)
                    if target_table:
                        working_soup = extracted
                        break
            if target_table:
                tables = [target_table]

        if not tables:
            working_soup, tables = self._extract_tables(working_soup)
        if not tables:
            return pd.DataFrame()

        if not target_table:
            target_table = next(
                (
                    table
                    for table in tables
                    if all(keyword in table.get_text() for keyword in ("Playing Time", "Performance", "Penalty Kicks"))
                ),
                tables[0],
            )

        headings = self._collect_headings(target_table)
        body = target_table.find('tbody') or target_table
        rows = []
        for row in body.find_all('tr'):
            parsed = self._parse_team_row(row)
            if parsed:
                rows.append(parsed)

        if not headings or not rows:
            return pd.DataFrame()

        max_cols = max(len(headings), max(len(row) for row in rows))
        if len(headings) < max_cols:
            headings = [''] * (max_cols - len(headings)) + headings

        aligned_rows = [row + [''] * (max_cols - len(row)) for row in rows]
        df = pd.DataFrame(aligned_rows, columns=headings[:max_cols])
        return df.replace('', pd.NA).dropna(how='all').reset_index(drop=True)

    def _fix_encoding(self, value):
        """Best-effort fix for strings that arrived double-encoded (Ã, â, etc.)."""
        if isinstance(value, str) and any(marker in value for marker in ("Ã", "Â", "¢", "â")):
            try:
                return value.encode("latin1").decode("utf-8")
            except UnicodeEncodeError:
                return value
        return value
    
    def fbref_request(self, url):
        """Obtiene el HTML de una página de FBref usando un navegador headless.
        
        Args:
            url (str): URL completa o path relativo de la página de FBref.
                      Si es relativo (empieza con '/'), se construye la URL completa.
        
        Returns:
            str: HTML completo de la página.
        """
        if url.startswith('/'):
            full_url = f'https://fbref.com{url}'
        else:
            full_url = url

        # Equipos, rivales y jugadores de una stat salen de la misma página
        cached_at, cached_html = self._html_cache.get(full_url, (None, None))
        if cached_html and time.monotonic() - cached_at < _CACHE_SECONDS:
            return cached_html

        from pydoll.browser import Chrome  # pesado: se importa solo si se usa FBRef

        async def _wait_for_page(tab, timeout=_PAGE_READY_TIMEOUT):
            loop = asyncio.get_running_loop()
            deadline = loop.time() + timeout
            while loop.time() < deadline:
                # "Just a moment..." es la verificación de Cloudflare, que se resuelve sola
                ready = _script_value(await tab.execute_script(
                    "return document.readyState === 'complete'"
                    " && !document.title.startsWith('Just a moment')"
                    " && document.querySelector('table') !== null;"
                ))
                if ready:
                    break
                await asyncio.sleep(_PAGE_READY_POLL_INTERVAL)

        html = None

        async def _get_html():
            nonlocal html
            async with Chrome() as browser:
                tab = await browser.start()
                await tab.go_to(full_url)

                await _wait_for_page(tab)

                html = _script_value(await tab.execute_script(
                    "return document.documentElement.outerHTML;"
                )) or ''

                html = html.encode("utf-8", "replace").decode("utf-8", "replace")

                return html

        def _execute_fetch():
            nonlocal html
            # Segundo intento si la página no llegó a cargar ninguna tabla
            for _ in range(2):
                html = None
                try:
                    asyncio.run(_get_html())
                except PermissionError:
                    # Windows: Chrome todavía tiene tomado su perfil temporal al borrarlo
                    if html is None:
                        raise
                if '<table' in html:
                    break
            return html

        try:
            asyncio.get_running_loop()
        except RuntimeError:
            result = _execute_fetch()
        else:
            result = _HTML_FETCH_EXECUTOR.submit(_execute_fetch).result()
        if '<title>Just a moment' in result:
            raise FbrefConnectionError(full_url)
        time.sleep(3)  # FBRef limita la cantidad de pedidos por minuto
        if '<table' in result:
            self._html_cache[full_url] = (time.monotonic(), result)
        return result
         
    def get_player_season_stats(self, stat, league, season=None, save_csv=False, add_page_name=False):
        """Get players season stats for a particular stat.

        Args:
            stat (str): stat possible (is a list)
            league (str): Possible leagues in get_available_leagues("Fbref")
            season (str, optional): Possible season in get_available_season_for_leagues("Fbref", league). Defaults to None (that gets you the most recent season)
            save_csv (bool, optional): If true, it saves the tables as a csv. Defaults to False.
            add_page_name (bool, optional): If true it adds the stat name to all the columns. Defaults to False
            
        Returns:
            df_data: DataFrame with the data for that particular stat selected as a param
        """
        
        print("Starting to scrape player data from Fbref...")
        #possible_stats_exception(self.possible_stats, stat)
        
        leagues = get_possible_leagues_for_page(league, season, 'Fbref')
        
        today = datetime.now().strftime('%Y-%m-%d')
        
        if league == 'Big 5 European Leagues' and season == None:
            path = f'/en/comps/{leagues[league]["id"]}/{stat}/players/{leagues[league]["slug"]}-Stats'
        elif league == 'Big 5 European Leagues' and season != None:
            path = f'/en/comps/{leagues[league]["id"]}/{season}/{stat}/players/{season}/{leagues[league]["slug"]}-Stats'
        elif season != None:
            path = f'/en/comps/{leagues[league]["id"]}/{season}/{stat}/{season}/{leagues[league]["slug"]}-Stats'
        else:
            path = f'/en/comps/{leagues[league]["id"]}/{stat}/{leagues[league]["slug"]}-Stats'

        
        """Most of the code is from @BeGriffis (Twitter): 
        https://github.com/griffisben/griffis_soccer_analysis/blob/main/griffis_soccer_analysis/fbref_code.py
        """
        response = self.fbref_request(path)
        soup = BeautifulSoup(response, "html.parser")
        table = self._find_table_by_id(soup, f'stats_{_TABLE_ID_BY_STAT.get(stat, stat)}')
        if table is None:
            raise ValueError(f"FBRef no devolvió la tabla de jugadores de '{stat}' en {path}")

        # La primera columna (Rk) es un <th> en cada fila, por eso no está en parse_row
        headings = [th.get_text() for th in table.find('thead').find_all('th', scope='col')][1:]
        rows = [self.parse_row(row) for row in table.find('tbody').find_all('tr')]
        rows = [row for row in rows if row]
        df_data = pd.DataFrame(rows)
        # Una columna vacía para todos es una stat que FBRef no publica: NaN, no 0
        empty_columns = (df_data == '').all()
        df_data = df_data.replace('', 0)
        df_data.loc[:, empty_columns] = np.nan
        df_data.columns = headings
        if 'Matches' in df_data.columns:
            df_data = df_data.drop(columns=['Matches'])
        if league != 'Big 5 European Leagues':
            df_data.insert(4, 'Comp', [league]*len(df_data))
        df_data = df_data.map(self._fix_encoding)

        if add_page_name:
            new_columns = [f'{stat}_' + col if col != 'Player' else col for col in df_data.columns]
            df_data.columns = new_columns

        if save_csv:
            df_data.to_csv(f'{league} - {stat} - {today}.csv')
        
        return df_data

    def get_all_player_season_stats(self, league, season, save_csv=False):
        """Gets a table of ALL the stats in a players page.

        Args:
            league (str): Possible leagues in get_available_leagues("Fbref")
            save_csv (bool, optional): If true, it saves the tables as a csv. Defaults to False.

        Returns:
            data: DataFrame with all the stats of players
            gk_data: DataFrame with all the stats relevant to goalkeepers
        """
        
        today = datetime.now().strftime('%Y-%m-%d')
        data = pd.DataFrame()
        gk_data = pd.DataFrame()
        for stat in self.possible_stats:
            print(stat)
            if stat in ['keepers', 'keepersadv']:
                placeholder = self.get_player_season_stats(f'{stat}',league, season, False, True)
                if len(gk_data) == 0:
                    gk_data = pd.concat([gk_data, placeholder], axis=1)
                else:
                    gk_data = gk_data.merge(placeholder, on='Player', how='left')
            else:
                placeholder = self.get_player_season_stats(f'{stat}',league, season, False, True)
                if len(data) == 0:
                    data = pd.concat([data, placeholder], axis=1)
                else:
                    data = data.merge(placeholder, on='Player', how='left')
        
        if save_csv:
              data.to_csv(f'{league} - {stat} - player stats - {today}.csv')

        #To avoid duplicates of players that played for two clubs in the same competition
        data = data.drop_duplicates(subset=['Player', 'stats_Squad']).reset_index(drop=True)
        gk_data = gk_data.drop_duplicates(subset=['Player', 'keepers_Squad']).reset_index(drop=True)

        return data, gk_data
    
    def get_slice_text_colors(self, player_df):
        sublists, sublist = [], []
        for item in list(player_df.iloc[:, 0]):
            if item is np.nan:
                if sublist:  # Si la sublist no está vacía
                    sublists.append(sublist.copy())
                    sublist.clear()  # Reiniciar la sublist
            else:
                sublist.append(item)
        if sublist:
            sublists.append(sublist.copy())

        slice_colors = ["#2a6f97"] * len(sublists[0]) + ["#588b8b"] * len(sublists[1]) + ["#8d0801"] * len(sublists[2])
        text_colors = ["#FFFFFF"] * len(sublists[0]) + ["#000000"] * len(sublists[1]) + ["#FFFFFF"] * len(sublists[2])
        return slice_colors, text_colors
    
    def get_player_percentiles(self, path):
        """Gets you a table with the stats and percentiles of a certain player, if they have them.

        Args:
            path (str): URL to a player page in Fbref. Example: https://fbref.com/en/players/90a0bb3b/Victor-Malcorra

        Returns:
            player_df: DataFrame with the stats and values of the percentiles.
        """
        tables = self._read_tables_by_id(path, r'^scout_summary')
        if not tables:
            raise PlayerDoesntHaveInfo(path)
        player_df = tables[0]
        return player_df
    
    def get_all_dfs(self, path):
        data = pd.read_html(StringIO(self.fbref_request(path)))
        return data
    
    def get_player_similarities(self, path):
        """Gets you a table of player similarities.

        Args:
            path (str): URL to a player page in Fbref. Example: https://fbref.com/en/players/90a0bb3b/Victor-Malcorra

        Returns:
            data: DataFrame with the names of the players similar.
        """
        tables = self._read_tables_by_id(path, r'^similar_')
        if not tables:
            raise PlayerDoesntHaveInfo(path)
        data = tables[0]
        return data
    
    def get_match_shots(self, path):
        tables = self._read_tables_by_id(path, r'^shots_all$')
        if not tables:
            raise MatchDoesntHaveInfo(path)
        data = tables[0]
        data.columns = data.columns.droplevel(0)
        return data
    
    def get_general_match_team_stats(self, path):
        tables = self._read_tables_by_id(path, r'^stats_[0-9a-f]{8}_summary$')
        if len(tables) < 2:
            raise MatchDoesntHaveInfo(path)
        local_df, visit_df = tables[0], tables[1]
        return local_df, visit_df

    def get_tournament_table(self, path):
        """Gets you the table of the league.

        Args:
            path (str): URL of the page of the league. Example: https://fbref.com/en/comps/21/Primera-Division-Stats

        Returns:
            data: DataFrame with the table.
        """
        tables = self._read_tables_by_id(path, r'^results.*_overall$')
        if not tables:
            raise ValueError(f'FBRef no devolvió una tabla de posiciones en {path}')
        data = tables[0]
        return data