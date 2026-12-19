"""
Chequea los métodos principales de cada módulo contra las fuentes reales.

    python checks/live_check.py                    # todo
    python checks/live_check.py fotmob sofascore   # solo algunos módulos

No alcanza con que un método no dé error: cada uno valida que los datos tengan sentido.
Termina con código 1 si algún método falla o la fuente bloquea los pedidos.

SofaScore, Transfermarkt y FBRef bloquean las IP de la nube: hay que correrlo desde una
conexión hogareña. GitHub Actions solo chequea FotMob y 365Scores (.github/workflows/check.yml).
"""
import argparse
import contextlib
import io
import os
import sys
import time

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import pandas as pd

# Usar el código del repo aunque haya otra versión instalada con pip
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import LanusStats as ls
from LanusStats import visualizations as viz

# Partidos terminados y jugadores con carrera larga: los datos no deberían cambiar
FOTMOB_MATCH = 4193851  # Bournemouth 2-2 Manchester United, 13/04/2024
SOFASCORE_MATCH = 'https://www.sofascore.com/es/football/match/banfield-racing-club/pobsuob#id:15270114'
SCORES365_MATCH = (
    'https://www.365scores.com/es-mx/football/match/copa-de-la-liga-profesional-7214/'
    'lanus-union-santa-fe-869-7206-7214#id=4033824'
)
FBREF_MATCH = 'https://fbref.com/en/matches/cc5b4244/Manchester-United-Fulham-August-16-2024-Premier-League'
FBREF_TABLE = 'https://fbref.com/en/comps/9/Premier-League-Stats'
FOTMOB_MATCH_KEEPERS = 5795525  # Arsenal - Manchester City, 2026/27: informa el arquero en cada tiro
HAALAND_FOTMOB = 737066
MORENO_TM = '456617'

BLOCKED = (ls.SofaScoreConnectionError, ls.FotMobConnectionError, ls.FbrefConnectionError, ls.TransfermarktConnectionError,
           ls.ThreeSixFiveScoresConnectionError)
KNOWN_DOWN = (ls.DataFactoryConnectionError,)


def table(df, rows, *columns):
    """Valida cantidad mínima de filas y que las columnas clave existan y tengan datos."""
    assert isinstance(df, pd.DataFrame), f'devolvió {type(df).__name__}, no un DataFrame'
    assert len(df) >= rows, f'{len(df)} filas, se esperaban al menos {rows}'
    for column in columns:
        assert column in df.columns, f'falta la columna {column}'
        assert df.loc[:, df.columns == column].notna().any(axis=None), f'la columna {column} vino vacía'
    return f'{len(df)} filas'


def tables(pair, rows, *columns):
    return ' y '.join(table(df, rows, *columns) for df in pair)


def equal(value, expected):
    assert value == expected, f'devolvió {value!r}, se esperaba {expected!r}'
    return 'valor correcto'


def keys(data, *expected):
    missing = [key for key in expected if key not in data]
    assert not missing, f'faltan las claves {missing}'
    return f'{len(data)} claves'


def figure(_):
    assert plt.get_fignums() and plt.gcf().axes, 'no dibujó nada'
    plt.close('all')
    return 'gráfico'


def fotmob():
    fm = ls.FotMob()
    league, season = 'Premier League', '2025/2026'
    yield 'search_player', lambda: equal(fm.search_player('haaland').iloc[0]['player_id'], HAALAND_FOTMOB)
    yield 'search_team', lambda: equal(fm.search_team('lanus').iloc[0]['name'], 'Lanús')
    yield 'search_player (muchos)', lambda: table(fm.search_player('martinez'), 20, 'player_id', 'name')
    yield 'get_fixtures (Apertura y Clausura)', lambda: equal(fm.get_fixtures('Argentina Primera Division', '2025')['season'].nunique(), 2)
    yield 'search_player (sin resultados)', lambda: equal(len(fm.search_player('zzzzqqq')), 0)
    yield 'get_fixtures', lambda: table(fm.get_fixtures(league, season), 380, 'match_id', 'date', 'home_score')
    yield 'get_match_shotmap', lambda: table(fm.get_match_shotmap(FOTMOB_MATCH), 28, 'x', 'y', 'expectedGoals', 'teamName')
    yield 'get_match_shotmap (arqueros)', lambda: table(fm.get_match_shotmap(FOTMOB_MATCH_KEEPERS), 5, 'x', 'y', 'keeperName')
    yield 'get_general_match_stats', lambda: table(fm.get_general_match_stats(FOTMOB_MATCH), 20, 'title', 'home', 'away')
    yield 'get_team_colors', lambda: equal(len(fm.get_team_colors(FOTMOB_MATCH)), 2)
    yield 'get_season_tables', lambda: table(fm.get_season_tables(league, season), 20, 'name', 'pts')
    yield 'get_players_stats_season', lambda: equal(fm.get_players_stats_season(league, season, 'goals').iloc[0]['name'], 'Erling Haaland')
    yield 'get_teams_stats_season', lambda: table(fm.get_teams_stats_season(league, season, 'rating_team'), 20, 'name', 'value')
    yield 'get_player_data', lambda: equal(fm.get_player_data(HAALAND_FOTMOB)['name'], 'Erling Haaland')
    yield 'get_player_shotmap', lambda: table(fm.get_player_shotmap('0', '0', HAALAND_FOTMOB), 1, 'x', 'y', 'expectedGoals')
    yield 'get_player_percentiles', lambda: table(fm.get_player_percentiles('0', '0', HAALAND_FOTMOB), 10, 'title', 'percentileRank')
    yield 'fotmob_match_momentum_plot', lambda: figure(viz.fotmob_match_momentum_plot(FOTMOB_MATCH))
    yield 'fotmob_hexbin_shotmap', lambda: figure(viz.fotmob_hexbin_shotmap('0', '0', HAALAND_FOTMOB))


def sofascore():
    ss = ls.SofaScore()
    player = 'Santiago Sosa'

    def searched_match():
        match = ss.search_match('Banfield Racing').iloc[0]
        assert {'Banfield', 'Racing Club'} == {match['home_name'], match['away_name']}, 'trajo otros equipos'
        return equal(ss.get_team_names(match['match_url']), (match['home_name'], match['away_name']))

    yield 'search_player', lambda: equal(ss.search_player('haaland').iloc[0]['name'], 'Erling Haaland')
    yield 'search_team', lambda: equal(ss.search_team('lanus').iloc[0]['team_id'], 3218)
    yield 'search_match', searched_match
    yield 'search_match (otro deporte)', lambda: equal(len(ss.search_match('federer nadal')), 0)
    yield 'get_fixtures', lambda: table(ss.get_fixtures('Premier League', '25/26'), 380, 'match_url', 'date', 'round', 'home_score')
    yield 'get_match_data', lambda: keys(ss.get_match_data(SOFASCORE_MATCH), 'event')
    yield 'get_team_names', lambda: equal(ss.get_team_names(SOFASCORE_MATCH), ('Banfield', 'Racing Club'))
    yield 'get_match_shotmap', lambda: table(ss.get_match_shotmap(SOFASCORE_MATCH), 20, 'x', 'y', 'shotType', 'teamName')
    yield 'get_match_momentum', lambda: table(ss.get_match_momentum(SOFASCORE_MATCH), 80, 'minute', 'value')
    yield 'get_players_match_stats', lambda: tables(ss.get_players_match_stats(SOFASCORE_MATCH), 11, 'name', 'minutesPlayed')
    yield 'get_players_average_positions', lambda: tables(ss.get_players_average_positions(SOFASCORE_MATCH), 11, 'averageX', 'averageY')
    yield 'get_player_ids', lambda: keys(ss.get_player_ids(SOFASCORE_MATCH), player)
    yield 'get_player_heatmap', lambda: table(ss.get_player_heatmap(SOFASCORE_MATCH, player), 5, 'x', 'y')
    yield 'get_player_match_events', lambda: table(ss.get_player_match_events(SOFASCORE_MATCH, player), 5, 'category', 'x', 'y')
    yield 'get_player_season_heatmap', lambda: table(ss.get_player_season_heatmap('Argentina Liga Profesional', '2024', 832213), 100, 'x', 'y')
    yield 'scrape_league_stats', lambda: table(ss.scrape_league_stats('Premier League', '25/26'), 400, 'player', 'team', 'goals', 'rating')
    yield 'sofascore_plot_match_events', lambda: figure(viz.sofascore_plot_match_events(SOFASCORE_MATCH, player, dashboard=True))


def transfermarkt():
    tm = ls.Transfermarkt()
    name = 'Marcelino Moreno'
    yield 'search_player', lambda: equal(str(tm.search_player(name).iloc[0]['player_id']), MORENO_TM)
    yield 'search_team', lambda: equal(tm.search_team('lanus').iloc[0]['team_id'], 333)
    yield 'search_player (sin resultados)', lambda: equal(len(tm.search_player('zzzzqqq')), 0)
    yield 'get_player_market_value', lambda: table(tm.get_player_market_value(MORENO_TM), 10, 'y', 'datum_mw', 'verein')
    yield 'get_player_transfer_history', lambda: table(tm.get_player_transfer_history(MORENO_TM), 3, 'club_from', 'club_to')
    yield 'get_player_played_data', lambda: table(tm.get_player_played_data(name, MORENO_TM), 40, 'Competition', 'Club', 'Played', 'Minutes played')
    yield 'get_player_played_data (by_match)', lambda: table(tm.get_player_played_data(name, MORENO_TM, by_match=True), 400, 'opponent', 'position', 'minutes')
    yield 'get_player_positions_played', lambda: table(tm.get_player_positions_played(name, MORENO_TM), 5, 'Position', 'Matches')
    yield 'scrape_players_for_teams', lambda: table(tm.scrape_players_for_teams('CA Lanus', '333', '2025'), 20, 'Jugadores', 'Valor de mercado', 'Año nac.')
    yield 'get_league_teams_valuations', lambda: table(tm.get_league_teams_valuations('LaLiga', '2025'), 20, 'Club', 'Total market value (M€)')
    yield 'get_keepers_penalty_data', lambda: tables(tm.get_keepers_penalty_data('Emiliano Martinez', '111873'), 5, 'Date', 'Penalty Kicker')
    yield 'get_head_coach_historical_data', lambda: table(tm.get_head_coach_historical_data('Pep Guardiola', '5672'), 4, 'Nombramiento')
    yield 'transfermarkt_player_market_value', lambda: figure(viz.transfermarkt_player_market_value(MORENO_TM))


def scores365():
    s3 = ls.ThreeSixFiveScores()

    def heatmap(side):
        match = s3.get_match_data(SCORES365_MATCH)
        names = {member.get('id'): member.get('name') for member in match['members']}
        lineup = match[f'{side}Competitor']['lineups']['members']
        player = next(names[member['id']] for member in lineup if member.get('heatMap'))
        assert s3.get_player_heatmap_match(player, SCORES365_MATCH).size[0] > 100, 'imagen vacía'
        return 'imagen'

    yield 'get_match_shotmap', lambda: table(s3.get_match_shotmap(SCORES365_MATCH), 31, 'xg', 'side', 'line', 'shot_outcome')
    yield 'get_match_general_stats', lambda: table(s3.get_match_general_stats(SCORES365_MATCH), 40, 'name', 'value', 'team_name')
    yield 'get_general_match_stats', lambda: table(s3.get_general_match_stats(SCORES365_MATCH), 40, 'name', 'value', 'equipo')
    yield 'get_match_time_stats', lambda: keys(s3.get_match_time_stats(SCORES365_MATCH), 'actualPlayTime')
    yield 'get_players_info', lambda: table(s3.get_players_info(SCORES365_MATCH), 30, 'id', 'name')
    yield 'get_player_heatmap_match (local)', lambda: heatmap('home')
    yield 'get_player_heatmap_match (visitante)', lambda: heatmap('away')
    yield 'get_league_top_players_stats', lambda: table(s3.get_league_top_players_stats('Primera Division Argentina'), 50, 'name', 'value', 'estadistica')
    yield 'threesixfivescores_match_shotmap', lambda: figure(viz.threesixfivescores_match_shotmap(SCORES365_MATCH))


def fbref():
    fb = ls.Fbref()
    league, season = 'Premier League', '2024-2025'
    yield 'get_teams_season_stats', lambda: table(fb.get_teams_season_stats('stats', league, season), 20, 'Squad', 'Gls')
    yield 'get_player_season_stats', lambda: table(fb.get_player_season_stats('stats', league, season), 500, 'Player', 'Squad', 'Gls')
    yield 'get_vs_and_teams_season_stats', lambda: tables(fb.get_vs_and_teams_season_stats('shooting', league, season), 20, 'Squad', 'Sh')
    yield 'get_player_season_stats (Big 5)', lambda: table(fb.get_player_season_stats('stats', 'Big 5 European Leagues', season), 2500, 'Player', 'Comp')
    yield 'get_tournament_table', lambda: table(fb.get_tournament_table(FBREF_TABLE), 20, 'Squad', 'Pts')
    yield 'get_general_match_team_stats', lambda: tables(fb.get_general_match_team_stats(FBREF_MATCH), 11)


def datafactory():
    df = ls.DataFactory()
    # Sin un partido de ejemplo conocido: por ahora solo detecta si el servidor volvió
    yield 'servidor', lambda: keys(df.make_request('Primera Division Argentina', '12345'), 'match')


MODULES = {
    'fotmob': fotmob, 'sofascore': sofascore, 'transfermarkt': transfermarkt,
    '365scores': scores365, 'fbref': fbref, 'datafactory': datafactory,
}


def run(check, retries=1):
    """Devuelve (estado, detalle, segundos). Reintenta una vez por si fue un corte puntual."""
    for attempt in range(retries + 1):
        start = time.time()
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                detail = check()
            return 'OK', detail, time.time() - start
        except KNOWN_DOWN as e:
            return 'CAIDO', str(e)[:120], time.time() - start
        except Exception as e:
            status = 'BLOQUEADO' if isinstance(e, BLOCKED) else 'FALLA'
            result = status, f'{type(e).__name__}: {str(e)[:160]}', time.time() - start
            plt.close('all')
            if attempt < retries:
                time.sleep(5)
    return result


def main():
    parser = argparse.ArgumentParser(description='Chequea LanusStats contra las fuentes reales.')
    parser.add_argument('modules', nargs='*', help=f'módulos a chequear: {", ".join(MODULES)}')
    args = parser.parse_args()
    unknown = set(args.modules) - set(MODULES)
    if unknown:
        parser.error(f'módulos desconocidos: {", ".join(sorted(unknown))}')

    rows = []
    for module in args.modules or MODULES:
        for name, check in MODULES[module]():
            status, detail, seconds = run(check)
            detail = ' '.join(detail.split()).replace('|', '/')
            rows.append((status, module, name, f'{seconds:.0f}s', detail))
            print(f'{status:<10}{module:<14}{name:<38}{seconds:>4.0f}s  {detail}', flush=True)

    count = {status: sum(row[0] == status for row in rows) for status in ('OK', 'FALLA', 'BLOQUEADO', 'CAIDO')}
    summary = ', '.join(f'{status}: {total}' for status, total in count.items() if total)
    print(f'\n{summary}')
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as file:
            file.write(f'## {summary}\n\n| Estado | Módulo | Método | Tiempo | Detalle |\n|---|---|---|---|---|\n')
            file.writelines('| ' + ' | '.join(row) + ' |\n' for row in rows)
    return 1 if count['FALLA'] or count['BLOQUEADO'] else 0


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    sys.exit(main())
