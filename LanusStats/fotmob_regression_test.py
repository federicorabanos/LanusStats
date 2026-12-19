"""Tests sin red de FotMob. Ejecutar con: python -m pytest LanusStats/fotmob_regression_test.py"""
import pytest

from LanusStats.exceptions import FotMobSeasonNotAvailable, InvalidSeasonException
from LanusStats.fotmob import FotMob, _FotMobResponse

PLAYER = {
    'id': 1,
    'statSeasons': [
        {'seasonName': '2026/2027', 'tournaments': [{'name': 'Premier League', 'tournamentId': 47, 'entryId': '0-0'}]},
        {'seasonName': '2025/2026', 'tournaments': [{'name': 'Premier League', 'tournamentId': 47, 'entryId': '1-0'}]},
    ],
    'firstSeasonStats': {'shotmap': [{'id': 10}]},
}


def test_team_colors_replace_white_in_any_case(monkeypatch):
    colors = {'darkMode': {'home': '#D71921', 'away': '#FFFFFF'}, 'lightMode': {'home': '#D71921', 'away': '#2B3737'}}
    fotmob = FotMob()
    monkeypatch.setattr(fotmob, 'request_match_details', lambda _: _FotMobResponse({'general': {'teamColors': colors}}))
    assert fotmob.get_team_colors(1) == ('#D71921', '#2B3737')


@pytest.mark.parametrize('season, expected', [
    ('25/26', '2025/2026'), ('2025/2026', '2025/2026'), ('2025', '2025'),
    ('2025-Clausura', '2025 - Clausura'), ('2025 - Clausura', '2025 - Clausura'),
])
def test_normalize_season(season, expected):
    assert FotMob._normalize_season(season) == expected


def test_unknown_season_raises_instead_of_returning_the_current_one(monkeypatch):
    fotmob = FotMob()
    current = {'allAvailableSeasons': ['2026/2027'], 'details': {'selectedSeason': '2026/2027'}}
    monkeypatch.setattr(fotmob, '_get_page_props', lambda path: current)
    with pytest.raises(InvalidSeasonException):
        fotmob._get_league_page(47, '1990/1991')


def test_player_season_by_index_or_name(monkeypatch):
    fotmob = FotMob()
    monkeypatch.setattr(fotmob, 'get_player_data', lambda player_id: PLAYER)
    assert len(fotmob.get_player_shotmap('0', '0', 1)) == 1
    assert len(fotmob.get_player_shotmap('26/27', 'premier league', 1)) == 1
    with pytest.raises(FotMobSeasonNotAvailable):
        fotmob.get_player_season_stats('1', '0', 1)
