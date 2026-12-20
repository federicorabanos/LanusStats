"""Tests sin red de búsqueda, fixtures y errores. Ejecutar con: python -m pytest LanusStats/search_regression_test.py"""
import pytest
import requests

from LanusStats.exceptions import (
    InvalidStrType, LeagueDoesntHaveInfo, MatchDoesntHaveInfo, SofaScoreConnectionError, ThreeSixFiveScoresConnectionError,
)
from LanusStats.fotmob import FotMob
from LanusStats.sofascore import SofaScore, cffi_requests
from LanusStats.threesixfivescores import ThreeSixFiveScores
from LanusStats.transfermarkt import Transfermarkt


class Response:
    ok = True
    status_code = 200

    def __init__(self, data=None, content=b''):
        self.data, self.content = data, content

    def json(self):
        return self.data


def test_fotmob_search_player_skips_coaches(monkeypatch):
    options = [
        {'text': 'Pep Guardiola|1', 'payload': {'id': '1', 'isCoach': True, 'teamName': ''}},
        {'text': 'Sergi Guardiola|2', 'payload': {'id': '2', 'isCoach': False, 'teamName': ''}},
    ]
    fotmob = FotMob()
    monkeypatch.setattr(fotmob, '_get', lambda url: Response({'squadMemberSuggest': [{'options': options}]}))
    df = fotmob.search_player('guardiola')
    assert df['player_id'].tolist() == [2]
    assert df['team_id'].isna().all()


def test_fotmob_fixtures_status_and_score(monkeypatch):
    def match(match_id, **status):
        return {'id': str(match_id), 'round': '1', 'home': {'id': '10', 'name': 'A'}, 'away': {'id': '11', 'name': 'B'}, 'status': status}

    matches = [
        match(1, utcTime='2026-08-21T19:00:00Z', finished=True, started=True, scoreStr='3 - 0'),
        match(2, utcTime='2026-08-21T19:00:00.000Z', started=False),
        match(3, utcTime=None, cancelled=True),
    ]
    fotmob = FotMob()
    monkeypatch.setattr(fotmob, '_get_league_page', lambda *_, **__: {
        'details': {'selectedSeason': '2026/2027'}, 'fixtures': {'allMatches': matches},
    })
    df = fotmob.get_fixtures('Premier League', '2026/2027')
    assert df['status'].tolist() == ['finished', 'notstarted', 'canceled']
    assert df.loc[0, ['home_score', 'away_score']].tolist() == [3, 0]
    assert df['home_score'].isna().tolist() == [False, True, True]


def test_fotmob_fixtures_join_the_tournaments_of_a_split_season(monkeypatch):
    available = ['2026 - Clausura', '2026 - Apertura', '2025 - Clausura']

    def page(_, season, warn=True):
        name = '2026 - Clausura' if season == '2026' else FotMob._normalize_season(season)
        match = {
            'id': str(available.index(name)), 'home': {'id': '1', 'name': 'A'}, 'away': {'id': '2', 'name': 'B'},
            'status': {'utcTime': '2026-08-21T19:00:00Z', 'finished': True, 'scoreStr': '2 - 2', 'reason': {'short': 'Pen'}},
        }
        return {'details': {'selectedSeason': name}, 'allAvailableSeasons': available, 'fixtures': {'allMatches': [match]}}

    fotmob = FotMob()
    monkeypatch.setattr(fotmob, '_get_league_page', page)
    df = fotmob.get_fixtures('Argentina Primera Division', '2026')
    assert sorted(df['season']) == ['2026 - Apertura', '2026 - Clausura']
    assert (df['decided_by'] == 'Pen').all()
    assert len(fotmob.get_fixtures('Argentina Primera Division', '2026-Apertura')) == 1


def sofascore_event(event_id, sport='football'):
    return {
        'id': event_id, 'slug': 'a-b', 'customId': 'xyz', 'startTimestamp': 1772152200,
        'tournament': {'name': 'T', 'category': {'sport': {'slug': sport}}}, 'status': {'type': 'finished'},
        'homeTeam': {'id': 1, 'name': 'A'}, 'awayTeam': {'id': 2, 'name': 'B'}, 'homeScore': {'display': 2}, 'awayScore': {},
    }


def test_sofascore_search_match_only_returns_football(monkeypatch):
    sofascore = SofaScore()
    results = {'results': [{'entity': sofascore_event(5, 'tennis')}, {'entity': sofascore_event(6)}]}
    monkeypatch.setattr(sofascore, 'sofascore_request', lambda path: results)
    df = sofascore.search_match('a b')
    assert df['match_id'].tolist() == [6]
    assert sofascore.get_match_id(df.loc[0, 'match_url']) == '6'


def test_sofascore_fixtures_follow_pages_and_tolerate_missing_direction(monkeypatch):
    pages = {
        'last/0': {'events': [sofascore_event(1)], 'hasNextPage': True},
        'last/1': {'events': [sofascore_event(2)], 'hasNextPage': False},
        'next/0': {'error': {'code': 404}},
    }
    sofascore = SofaScore()
    monkeypatch.setattr(sofascore, '_get_league_season_ids', lambda *_: (1, 2))
    monkeypatch.setattr(sofascore, 'sofascore_request', lambda path: pages[path.split('/events/')[1]])
    assert len(sofascore.get_fixtures('Premier League', '26/27')) == 2


def test_sofascore_timeout_raises_library_error(monkeypatch):
    class Session:
        def get(self, *_, **__):
            raise cffi_requests.exceptions.Timeout('lento')

    sofascore = SofaScore()
    sofascore._session = Session()
    with pytest.raises(SofaScoreConnectionError):
        sofascore.sofascore_request('x')


def test_transfermarkt_search_without_results(monkeypatch):
    transfermarkt = Transfermarkt()
    monkeypatch.setattr(transfermarkt, '_get', lambda *_, **__: Response(content=b'<html></html>'))
    assert transfermarkt.search_player('zzz').empty
    assert transfermarkt.search_team('zzz').empty


@pytest.mark.parametrize('value', ['', '   ', None, 10])
def test_search_rejects_empty_or_non_string(value):
    with pytest.raises(InvalidStrType):
        FotMob().search_player(value)


def test_365scores_connection_and_unknown_match(monkeypatch):
    def timeout(*_, **__):
        raise requests.exceptions.Timeout

    scores = ThreeSixFiveScores()
    monkeypatch.setattr(requests, 'get', timeout)
    with pytest.raises(ThreeSixFiveScoresConnectionError):
        scores.get_match_data('https://x-1-2-3#id=1')
    monkeypatch.setattr(scores, '_get', lambda url: Response({}))
    with pytest.raises(MatchDoesntHaveInfo):
        scores.get_match_data('https://x-1-2-3#id=1')


@pytest.mark.parametrize('response', [{'results': [], 'page': 1, 'pages': 0}, {'error': {'code': 404}}])
def test_sofascore_league_without_player_stats(monkeypatch, response):
    sofascore = SofaScore()
    monkeypatch.setattr(sofascore, '_get_league_season_ids', lambda *_: (1, 2))
    monkeypatch.setattr(sofascore, 'sofascore_request', lambda path: response)
    with pytest.raises(LeagueDoesntHaveInfo):
        sofascore.scrape_league_stats('Premier League', '25/26')
