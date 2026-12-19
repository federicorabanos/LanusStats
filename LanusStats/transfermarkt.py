import requests
from bs4 import BeautifulSoup
import pandas as pd
import numpy as np
import re
import time
from .config import headers as request_headers
from .functions import get_possible_leagues, validate_search
from .exceptions import PlayerDoesntHaveInfo, TransfermarktConnectionError


TMAPI_URL = 'https://tmapi-alpha.transfermarkt.technology'

# positionId que usa Transfermarkt en los datos por partido
POSITIONS = {
    1: 'Goalkeeper', 2: 'Sweeper', 3: 'Centre-Back', 4: 'Left-Back', 5: 'Right-Back',
    6: 'Defensive Midfield', 7: 'Central Midfield', 8: 'Right Midfield', 9: 'Left Midfield',
    10: 'Attacking Midfield', 11: 'Left Winger', 12: 'Right Winger', 13: 'Second Striker',
    14: 'Centre-Forward',
}


class Transfermarkt:
    
    def __init__(self):
        self.page = "Transfermarkt"
    
    def _get(self, url, params=None):
        """GET a Transfermarkt. Un bloqueo puede venir como 403 o como un 202 sin contenido."""
        try:
            response = requests.get(url, params=params, headers=request_headers, timeout=30)
        except requests.exceptions.RequestException as e:
            raise TransfermarktConnectionError(url, type(e).__name__)
        if response.status_code not in (200, 404):
            raise TransfermarktConnectionError(url, f'HTTP {response.status_code}')
        return response

    def transfermarkt_request_to_soup(self, url):
        response = self._get(url)
        time.sleep(3)
        soup = BeautifulSoup(response.content, 'html.parser')
        return soup
    
    def _search(self, query, kind):
        """Filas del buscador de Transfermarkt para un tipo de resultado ('spieler' o 'verein')."""
        response = self._get(
            'https://www.transfermarkt.com.ar/schnellsuche/ergebnis/schnellsuche',
            params={'query': validate_search(query)},
        )
        soup = BeautifulSoup(response.content, 'html.parser')
        page = {'spieler': 'profil', 'verein': 'startseite'}[kind]
        rows = []
        for table in soup.find_all('table', {'class': 'items'}):
            for row in table.find('tbody').find_all('tr', recursive=False):
                link = row.select_one(f'td.hauptlink a[href*="/{page}/{kind}/"]')
                if link:
                    rows.append((int(re.search(r'/(\d+)', link['href']).group(1)), link, row))
        return rows

    def search_player(self, name):
        """Search players by name, to get the id that the player methods need.

        Args:
            name (str): Full or partial name. Example: 'Marcelino Moreno'

        Returns:
            df: DataFrame with player_id, name, position, club, age, nationality and market_value,
                best match first, up to 10. Empty if nothing was found.
        """
        rows = []
        for player_id, link, row in self._search(name, 'spieler'):
            position, club, age, nationality, value = row.find_all('td', recursive=False)[1:6]
            club = club.find('img')
            rows.append({
                'player_id': player_id,
                'name': link.get_text(strip=True),
                'position': position.get_text(strip=True) or None,
                'club': club.get('title') if club and club.get('title') != '---' else None,
                'age': pd.to_numeric(age.get_text(strip=True), errors='coerce'),
                'nationality': ', '.join(flag.get('title', '') for flag in nationality.find_all('img')) or None,
                'market_value': value.get_text(strip=True).replace('-', '') or None,
            })
        df = pd.DataFrame(rows, columns=['player_id', 'name', 'position', 'club', 'age', 'nationality', 'market_value'])
        return df.astype({'age': 'Int64'})

    def search_team(self, name):
        """Search teams by name, to get the id that scrape_players_for_teams needs.

        Args:
            name (str): Full or partial name. Example: 'Lanus'

        Returns:
            df: DataFrame with team_id, name, league, country and market_value, best match first, up to 10.
                Empty if nothing was found. Transfermarkt doesn't find names with '&' or '/': search 'Brighton', not 'Brighton & Hove Albion'.
        """
        rows = []
        for team_id, link, row in self._search(name, 'verein'):
            league = row.select_one('a[href*="/wettbewerb/"]')
            country = row.find('img', {'class': 'flaggenrahmen'})
            value = row.find_all('td', recursive=False)[4]
            rows.append({
                'team_id': team_id,
                'name': link.get_text(strip=True),
                'league': league.get_text(strip=True) if league else None,
                'country': country.get('title') if country else None,
                'market_value': value.get_text(strip=True).replace('-', '') or None,
            })
        return pd.DataFrame(rows, columns=['team_id', 'name', 'league', 'country', 'market_value'])

    def get_items_table(self, soup):
        table = soup.find('table', {'class': 'items'})
        return table
    
    def parse_name(self, name):
        parsed_name = '-'.join(name.lower().split())
        return parsed_name

    def get_head_coach_historical_data(self, name, headcoach_id):
        modified_name = self.parse_name(name)
        url = f'https://www.transfermarkt.com.ar/{modified_name}/stationen/trainer/{headcoach_id}/plus/1'
        soup = self.transfermarkt_request_to_soup(url)
        table = self.get_items_table(soup)
        
        try:
            headers = [header.get_text() for header in table.find_all('th')]
        except AttributeError:
            raise(PlayerDoesntHaveInfo(url))

        rows = []
        for row in table.find('tbody').find_all('tr'):
            cells = row.find_all('td')
            cells = [cell.get_text(strip=True) if cell.find('img') is None else cell.find('img')['src'] for cell in cells]
            rows.append(cells)
            
        df = pd.DataFrame(rows, columns=headers).drop(columns=['wappen'])
        return df
    
    def get_transfermarkt_age(self, date):
        age = date.split(' ')[0].split('/')[-1]
        try:
            age = int(age)
        except ValueError:
            age = None
        return age
    
    def get_season_id(self, season):
        if len(season.split('/')) > 1:
            season_id = season.split('/')[0]
        else:
            season_id = int(season) - 1
        return season_id
    
    def scrape_players_for_teams(self, team_name, team_id, season):
        season_id = self.get_season_id(season)
        team_name_url = self.parse_name(team_name)
        url = f'https://www.transfermarkt.com.ar/{team_name_url}/kader/verein/{team_id}/plus/1/galerie/0?saison_id={season_id}'
        soup = self.transfermarkt_request_to_soup(url)
        table = self.get_items_table(soup)

        # Encontrar los encabezados (th)
        headers = table.find('thead').find_all('th')

        # Obtener los nombres de las columnas
        column_names = [header.get_text(strip=True) for header in headers]
        column_names.append('Pais')
        column_names.append('Seg nacionalidad')
        del column_names[3]

        # Encontrar las filas (tr) en el cuerpo de la tabla (tbody)
        rows = table.find('tbody').find_all('tr')

        filas = []
        # Iterar sobre las filas y extraer los datos de las celdas (td)
        for row in rows:
            row_data = []
            cells = row.find_all('td')
            paises = row.find_all('img', {'class': 'flaggenrahmen'})
            lista_paises = [pais['title'] for pais in paises if not []]
            for cell in cells:
                row_data.append(cell.get_text(strip=True))
            for pais in lista_paises:
                row_data.append(pais)
            fila_final = [row_data[i] for i in range(len(row_data)) if i not in [2, 6, 10]]
            filas.append(fila_final)
            # Agregar la fila al DataFrame

        filas_df = []
        for elemento in range(0, len(filas), 3):
            del filas[elemento][1]
            filas_df.append(filas[elemento])
        try:
            df = pd.DataFrame(filas_df, columns=column_names)
        except ValueError:
            del column_names[-1]
            df = pd.DataFrame(filas_df, columns=column_names)
            
        df = df.rename(columns={
            'Altura': 'Fecha de nac.',
            'F. Nacim./Edad': 'Posicion',
            'Pie': 'Altura',
            'Fichado': 'Pie',
            'antes': 'Fichado'
        })
        df['equipo'] = team_name_url
        if "Club actual" in list(df.columns):
            df = df.drop(columns=['Fecha de nac.']).rename(columns={'Club actual': 'Fecha de nac.'})
        df['Año nac.'] = df['Fecha de nac.'].apply(self.get_transfermarkt_age)
        return df
    
    def get_league_teams_valuations(self, league, season):
        season_id = self.get_season_id(season)
        slug_league = get_possible_leagues(league, None, self.page)["Transfermarkt"][league]['slug']
        id_league = get_possible_leagues(league, None, self.page)["Transfermarkt"][league]['id']
        league_url = f'https://www.transfermarkt.com/{slug_league}/startseite/wettbewerb/{id_league}'
        league_url = league_url + '/plus/?saison_id=' + f'{season_id}'

        soup = self.transfermarkt_request_to_soup(league_url)
        div = soup.findAll('div', {'class':'responsive-table'})[0]
        data_table = div.find('table')

        dt_body = data_table.find('tbody')
        data = []
        rows = dt_body.find_all('tr')
        for row in rows:
            cols = row.find_all('td')
            cols = [ele.text.strip() for ele in cols]
            data.append(cols)

        df_total = pd.DataFrame(data, columns=[0, 'Club', 'Squad size', 'Mean age', 'Foreigners', 'Mean market value', 'Total market value (M€)']).drop(columns=0)
        return df_total

    def get_player_transfer_history(self, player_id):
        response = self._get(f'https://www.transfermarkt.com.ar/ceapi/transferHistory/list/{player_id}')
        time.sleep(3)
        transfer_df = pd.DataFrame(response.json()['transfers'])
        df_from = transfer_df['from'].apply(pd.Series).rename(columns={'clubName': 'club_from'})['club_from']
        df_to = transfer_df['to'].apply(pd.Series).rename(columns={'clubName': 'club_to'})['club_to']
        final_df = pd.concat([transfer_df, df_from, df_to], axis=1)
        return final_df
    
    def _get_names(self, resource, ids):
        """Map ids to names for 'clubs' or 'competitions'. Falls back to the id if it isn't found."""
        ids = sorted({str(i) for i in ids})
        names = {i: i for i in ids}
        for start in range(0, len(ids), 50):
            response = self._get(f'{TMAPI_URL}/{resource}', params={'ids[]': ids[start:start + 50]})
            if response.ok:
                names.update({str(item['id']): item['name'] for item in response.json()['data']})
        return names

    def _get_player_matches(self, player_id, include_national):
        """One row per match of the player's squads, whether he played or not."""
        url = f'https://www.transfermarkt.com.ar/ceapi/performance-game/{player_id}'
        response = self._get(url)
        performance = (response.json().get('data') or {}).get('performance') if response.ok else None
        if not performance:
            raise PlayerDoesntHaveInfo(url)

        rows = []
        for match in performance:
            game, clubs, stats = match['gameInformation'], match['clubsInformation'], match['statistics']
            if game['isNationalGame'] and not include_national:
                continue
            general, goals = stats['generalStatistics'], stats['goalStatistics']
            cards, time_played = stats['cardStatistics'], stats['playingTimeStatistics']
            rows.append({
                'match_id': game['gameId'],
                'date': (game['date'].get('dateTimeLocalized') or game['date']['dateTimeUTC'] or '')[:10],
                'season': game['season']['display'],
                'competition': game['competitionId'],
                'matchday': game['gameDay'],
                'venue': clubs['club']['venue'],
                'club': str(clubs['club']['clubId']),
                'opponent': str(clubs['opponent']['clubId']),
                'goals_for': clubs['club']['goalsTotal'],
                'goals_against': clubs['opponent']['goalsTotal'],
                'state': general['participationState'],
                'position': POSITIONS.get(general['positionId']),
                'started': bool(time_played.get('isStarting')),
                'subbed_in': (time_played.get('substitutedIn') or {}).get('minute'),
                'subbed_out': (time_played.get('substitutedOut') or {}).get('minute'),
                'minutes': time_played.get('playedMinutes') or 0,
                'goals': goals.get('goalsScoredTotal') or 0,
                'assists': goals.get('assists') or 0,
                'own_goals': goals.get('ownGoalsScored') or 0,
                'penalty_goals': goals.get('penaltyShooterGoalsScored') or 0,
                'goals_conceded_on_pitch': goals.get('opponentGoalsOnThePitch') or 0,
                'yellow': cards.get('yellowCardNet') or 0,
                'second_yellow': int(bool(cards.get('yellowRedCard'))),
                'red': int(bool(cards.get('redCard'))),
                'points': clubs['club']['points'],
                'is_national': game['isNationalGame'],
            })
        if not rows:
            raise PlayerDoesntHaveInfo(url)

        df = pd.DataFrame(rows)
        clubs = self._get_names('clubs', pd.concat([df['club'], df['opponent']]))
        df['club'], df['opponent'] = df['club'].map(clubs), df['opponent'].map(clubs)
        df['competition'] = df['competition'].map(self._get_names('competitions', df['competition']))
        return df

    def get_player_positions_played(self, player_name, player_id, include_national=False):
        """Matches, goals and assists of a player in each position.

        Args:
            player_name (str): Name of the player. Not used anymore, kept for compatibility.
            player_id (str): Id in the player URL. Example: '456617'
            include_national (bool, optional): Include national team matches. Defaults to False.

        Returns:
            df: DataFrame with Position, Matches, Goals and Assists. Matches without a
                position in Transfermarkt aren't included.
        """
        matches = self._get_player_matches(player_id, include_national)
        matches = matches[matches['state'] == 'played'].dropna(subset=['position'])
        df = matches.groupby('position').agg(
            Matches=('match_id', 'size'), Goals=('goals', 'sum'), Assists=('assists', 'sum')
        )
        return df.sort_values('Matches', ascending=False).rename_axis('Position').reset_index()

    def get_last_page(self, url):
        data = self._get(f'{url}/1')
        soup = BeautifulSoup(data.content, 'html.parser')
        pager_div = soup.find('div', class_='pager')
        try:
            last_page_li = pager_div.find('li', class_='tm-pagination__list-item tm-pagination__list-item--icon-last-page')
        except AttributeError:
            raise(PlayerDoesntHaveInfo(url))
        if last_page_li:
            last_page_link = last_page_li.find('a', class_='tm-pagination__link')
            if last_page_link:
                last_page = last_page_link['href'].split('/')[-1]
        return int(last_page)
    
    def get_keepers_penalty_data(self, player_name, player_id):
        player_name = self.parse_name(player_name)
        base_url = f'https://www.transfermarkt.com.ar/{player_name}/elfmeterstatistik/spieler/{player_id}/saison_id//wettbewerb_id//plus/1/page'
        last_page = self.get_last_page(base_url)
        columns = ['Seasons', 'Competition', 'Date', 'Final Result', 'Minute', 'Result after the penalty', 'Penalty Kicker']
        df_saved = pd.DataFrame(columns=columns)
        df_conceded = pd.DataFrame(columns=columns)    
        for page in range(1,last_page+1):
            soup = self.transfermarkt_request_to_soup(f'{base_url}/{page}')
            saved = soup.find_all('table', {'class': 'items'})[0]
            conceded = soup.find_all('table', {'class': 'items'})[1]
            for idx, dataframe in enumerate([saved, conceded]):
                data = []
                rows = dataframe.find_all('tr')

                for row in rows[1:]:
                    cols = row.find_all(['td', 'th'])
                    cols = [ele.text.strip() for ele in cols]
                    data.append([ele for ele in cols if ele])

                df = pd.DataFrame(data, columns=columns)
                if idx == 0:
                    df_saved = pd.concat([df_saved, df])
                else:
                    df_conceded = pd.concat([df_conceded, df])
        df_saved = df_saved.drop_duplicates().reset_index(drop=True)
        df_conceded = df_conceded.drop_duplicates().reset_index(drop=True)
        return df_saved, df_conceded
    
    def get_player_played_data(self, player_name, played_id, by_match=False, include_national=False):
        """Career stats of a player, by season, competition and club.

        Args:
            player_name (str): Name of the player. Not used anymore, kept for compatibility.
            played_id (str): Id in the player URL. Example: '456617'
            by_match (bool, optional): If True, returns one row per match (rival, position,
                minutes, cards...), including the ones the player missed. Defaults to False.
            include_national (bool, optional): Include national team matches. Defaults to False.

        Returns:
            df: DataFrame with the stats. If by_match is False, the last row is the total.
        """
        matches = self._get_player_matches(played_id, include_national)
        if by_match:
            return matches

        played = matches['state'] == 'played'
        matches = matches.assign(
            in_squad=matches['state'].isin(['played', 'in squad']),
            played=played,
            points=matches['points'].where(played),
            subbed_in=matches['subbed_in'].notna(),
            subbed_out=matches['subbed_out'].notna(),
            clean_sheet=played & (matches['goals_conceded_on_pitch'] == 0),
        )
        aggregations = {
            'Was in squad': ('in_squad', 'sum'), 'Played': ('played', 'sum'), 'PPP': ('points', 'mean'),
            'Goals': ('goals', 'sum'), 'Assists': ('assists', 'sum'), 'Own goals': ('own_goals', 'sum'),
            'Subbed In': ('subbed_in', 'sum'), 'Subbed out': ('subbed_out', 'sum'),
            'Yellow Cards': ('yellow', 'sum'), 'Double yellow': ('second_yellow', 'sum'), 'Red Cards': ('red', 'sum'),
            'Penalty Kicks': ('penalty_goals', 'sum'), 'Goals Conceded': ('goals_conceded_on_pitch', 'sum'),
            'Clean Sheets': ('clean_sheet', 'sum'), 'Minutes played': ('minutes', 'sum'),
        }
        df = matches.groupby(['season', 'competition', 'club'], sort=False).agg(**aggregations).reset_index()
        df = df.rename(columns={'season': 'Season', 'competition': 'Competition', 'club': 'Club'})
        total = matches.assign(Season='Total').groupby('Season').agg(**aggregations).reset_index()
        df = pd.concat([df, total.assign(Competition='', Club='')], ignore_index=True)
        df['Minutes per goal'] = (df['Minutes played'] / df['Goals'].where(df['Goals'] > 0)).round()
        df['PPP'] = df['PPP'].round(2)

        is_goalkeeper = matches.loc[played, 'position'].eq('Goalkeeper').any()
        return df.drop(columns=['Penalty Kicks', 'Minutes per goal', 'Assists'] if is_goalkeeper else ['Goals Conceded', 'Clean Sheets'])

    def get_player_market_value(self, player_id):
        response = self._get(f'https://www.transfermarkt.com.ar/ceapi/marketValueDevelopment/graph/{player_id}')
        time.sleep(3)
        values = pd.DataFrame(response.json()['list'])
        values['wappen'] = values['wappen'].apply(lambda x: np.nan if x == '' else x).ffill()
        player_name = response.json()['details_url'].split('/')[1].replace('-', ' ').title()
        values['player'] = player_name
        return values
        
        
    
