# Changelog

## [2.3.1] - 2026-12-19

### Fixed
- **`fotmob_match_momentum_plot`**: los colores de local y visitante estaban invertidos. Ahora también muestra el nombre de cada equipo.
- **FotMob `get_team_colors`**: devolvía blanco para algunos equipos, que no se veían en los gráficos.
- **SofaScore `scrape_league_stats`**: si SofaScore no publica estadísticas de jugadores para esa liga y temporada, levanta `LeagueDoesntHaveInfo` en vez de un `AttributeError`.

## [2.3.0] - 2026-12-19

### Added
- **Búsqueda**: `search_player` y `search_team` en FotMob, SofaScore y Transfermarkt, y `search_match` en SofaScore. Ya no hace falta copiar los IDs y las URLs a mano.
- **`get_fixtures(league, season)`** en FotMob y SofaScore: todos los partidos de una temporada con su ID, fecha, estado, resultado y si se definió por penales. En SofaScore también la URL que piden los métodos de partido.
- Error nuevo: `ThreeSixFiveScoresConnectionError`.
- Soporte para Python 3.14.

### Changed
- ⚠️ Python mínimo: 3.10. Antes decía 3.8, pero las dependencias actuales ya pedían 3.10.
- Instalación más liviana: dejan de ser dependencias `undetected-chromedriver`, `ipython` y `setuptools`.
- Los avisos salen por `logging` en vez de `print`.
- **365Scores**: espera 1 segundo entre pedidos en vez de 3.

### Fixed
- **365Scores**: si no responde o bloquea el pedido, levanta `ThreeSixFiveScoresConnectionError` en vez de quedarse esperando. Un partido inexistente levanta `MatchDoesntHaveInfo`.
- **SofaScore**: un timeout o corte de conexión levanta `SofaScoreConnectionError`.

### Removed
- ⚠️ `get_proxy`: no lo usaba ningún módulo.

## [2.2.0] - 2026-12-19

### Added
- **Transfermarkt `get_player_played_data`**: `by_match=True` devuelve una fila por partido (rival, posición, minutos, goles, tarjetas). `include_national=True` suma los partidos de selección, también en `get_player_positions_played`.
- **FotMob**: los métodos de jugador aceptan la temporada y la competición por nombre (`"2025/2026"`, `"Premier League"`), además de por posición.
- **FotMob y SofaScore**: las temporadas que no están cargadas en la librería se buscan solas.
- Temporada 2026/27 en FotMob, SofaScore y FBRef.
- Errores nuevos: `FotMobSeasonNotAvailable`, `FbrefConnectionError`, `TransfermarktConnectionError` y `DataFactoryConnectionError`.

### Changed
- **FotMob**: ya no abre un browser, lee las páginas públicas (1-2 s por pedido). `nodriver` deja de ser dependencia.
- ⚠️ **FotMob `get_players_stats_season` y `get_teams_stats_season`**: cambian las columnas. Ahora son `id`, `name`, `teamId`, `teamName`, `rank`, `stat`, `value`, `substat_value`, `matches`, `minutes` y `country`.
- ⚠️ **FBRef**: en stats de jugadores, una columna que FBRef no publica sale como `NaN`. Antes salía en 0, como si fuera un dato real.
- ⚠️ **Transfermarkt `get_player_played_data`**: ya no trae la columna vacía que seguía a `Season`.
- **FBRef**: cada página tarda unos 12 s en vez de 22, y las repetidas salen de caché por 10 minutos.

### Fixed
- **FotMob**: vuelven a andar los métodos de partidos, ligas y jugadores. Se corrigen los IDs de Liga Profesional, Copa de la Liga y Colombia en varias temporadas, y la tabla de la Euro 2021 (FotMob la llama 2020).
- **SofaScore**: Bolivia `2026` devolvía los datos de 2025.
- **Transfermarkt**: `get_player_played_data`, `get_player_positions_played` y `get_player_market_value`.
- **365Scores**: `get_league_top_players_stats`, `get_general_match_stats` y los heatmaps de visitantes.
- **FBRef**: stats de equipos que salían vacías, Big 5, tabla de posiciones y stats de partido.
- Faltaba `lxml` como dependencia: en una instalación nueva fallaban métodos de FBRef.
- **DataFactory**: si el servidor no responde, avisa a los 20 s en vez de quedarse esperando.

### Removed
- ⚠️ **FotMob**: `fotmob_request`.
- ⚠️ **FBRef**: `match_info_exception` y `player_info_exception`.

## [2.1.13] - 2026-10-03

### Changed
- Merge pull request #49 from federicorabanos/worktree-feat+sofascore-curl-cffi

## [2.1.12] - 2026-09-27

### Changed
- **SofaScore**: migrado de `undetected_chromedriver` (browser headless) a `curl_cffi` con impersonation de Safari. Reduce el tiempo de un scrape de liga completo de ~275s a ~20s, y elimina la dependencia de tener Chrome instalado y el riesgo de procesos zombie.
- **SofaScore**: los bloqueos de la API (403/429) ahora levantan `SofaScoreConnectionError` con un mensaje claro, en vez de propagarse como un `KeyError` confuso en el caller.

### Removed
- `faker` como dependencia de `setup.py` (solo la usaba el método viejo de SofaScore para generar User-Agents falsos).

## [2.1.11] - 2026-05-22

### Changed
- fix: mover publish a PyPI dentro del workflow de auto-version

## [2.1.10] - 2026-05-22

### Changed
- fix: reemplazar heredoc Python por bash puro en workflow

## [2.1.9] - 2026-05-22

### Changed
- **SofaScore**: el driver de Chrome ahora es persistente entre requests (sesión reutilizable). Reduce drásticamente el uso de RAM en loops — Chrome se abre una sola vez en lugar de una vez por request.
  - Se puede usar como context manager: `with SofaScore() as ss:` para cerrar automáticamente.
  - Método `close()` para cerrar manualmente la sesión.
  - `get_match_shotmap` refactorizado para usar la sesión compartida.
- **SofaScore**: type hints en todos los métodos públicos.

## [2.1.8] - 2026-05-22

### Changed
- `setup.py`: agregado `python_requires='>=3.8, <3.14'` para advertir al instalar en versiones incompatibles.
- `setup.py`: agregadas dependencias faltantes: `undetected-chromedriver`, `ipython`.

## [2.1.7] - 2026-05-21

### Fixed
- **FBRef**: corregido `UnicodeDecodeError` al obtener stats de jugadores de La Liga y ligas con caracteres especiales. La causa era el uso de `.decode("unicode_escape")` sobre HTML que el browser ya devuelve en UTF-8. ([PR #41](https://github.com/federicorabanos/LanusStats/pull/41))

## [2.1.6] - 2025

### Changed
- **FotMob `get_match_shotmap`**: enriquecido con `teamName`, `vs teamName`, `keeperName`, `liga`, `fecha`, `dia_partido`.
- **SofaScore `get_match_shotmap`**: enriquecido con `teamName`, `vs teamName`, `teamId`, `vs teamId`, `tournament`, `year`.

## [2.1.5] - 2025

### Fixed
- **SofaScore**: uso de chromedriver del sistema para evitar mismatch de versiones con `undetected_chromedriver`.

## [2.1.3] - 2025

### Fixed
- Detección de Chrome ampliada a más rutas en Linux/GitHub Actions.
- Restaurados imports relativos en `sofascore.py` y `functions.py`.

## [2.1.0] - 2025

### Changed
- **SofaScore**: migrado a `undetected_chromedriver` con detección automática de versión de Chrome.
- **FotMob**: migrado a `nodriver` para bypass automático de Cloudflare Turnstile.

## [2.0.0] - 2025

### Added
- Módulo `DataFactory`: pases, tiros, faltas, corners y cualquier incidencia de partido desde `datafactory.la`.
- Nuevas visualizaciones: `sofascore_plot_match_events`.
- Soporte para `get_player_match_events` en SofaScore.

## [1.9.0] - 2024

### Added
- Módulo `Transfermarkt`: valor de mercado, transferencias, planteles, valuaciones de liga, historial de DTs.
- Visualización `transfermarkt_player_market_value`.

## [1.8.0] - 2024

### Added
- Soporte para Big 5 European Leagues en FBRef.
- Nuevas ligas en SofaScore y FotMob.

## [1.0.0] - 2024

### Added
- Release inicial con módulos `Fbref`, `FotMob`, `SofaScore`, `ThreeSixFiveScores`.
- Visualizaciones: `fotmob_match_momentum_plot`, `fotmob_hexbin_shotmap`, `threesixfivescores_match_shotmap`.
