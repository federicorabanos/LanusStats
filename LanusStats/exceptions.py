class InvalidStat(Exception):
    def __init__(self, param, invalid_value, possible_values):
        super().__init__(f"Value '{invalid_value}' for param '{param}' is invalid. Possible values are {possible_values}.\nEl valor '{invalid_value}' para el parámetro '{param}' no es válido. Los valores válidos son: {possible_values}")

class InvalidLeagueException(Exception):
    def __init__(self, league, possible_leagues_list):
        self.message = f"League {league} is not valid for any of the possible leagues {possible_leagues_list}."
        super().__init__(self.message)
        
class InvalidSeasonException(Exception):
    def __init__(self, season, possible_seasons_list):
        self.message = f"Season {season} is not valid for any of the possible seasons for this league {possible_seasons_list}."
        super().__init__(self.message)

class PlayerDoesntHaveInfo(Exception):
    def __init__(self, path):
        self.message = f"Player in path {path} doesn't have enough information for this functions, try with another one.\nEl jugador en el path {path} no tiene la información para estas funciones, pruebe con otro."
        super().__init__(self.message)

class MatchDoesntHaveInfo(Exception):
    def __init__(self, path):
        self.message = f"Match in path {path} doesn't have enough information for this functions, try with another one.\nEl partido en el path {path} no tiene la información para estas funciones, pruebe con otro."
        super().__init__(self.message)
        
class LeagueDoesntHaveInfo(Exception):
    """Raised when the source doesn't publish player stats for a league and season."""
    def __init__(self, league, season):
        super().__init__(
            f"There are no player stats published for {league} {season} with those filters.\n"
            f"No hay estadísticas de jugadores publicadas para {league} {season} con esos filtros."
        )

class InvalidStrType(Exception):
    def __init__(self, param):
        self.message = f"{param} must be a string.\n{param} debe ser un string"
        super().__init__(self.message)

class FotMobConnectionError(Exception):
    """Raised when FotMob blocks the connection (Cloudflare challenge not resolved)."""
    def __init__(self, status, content_preview):
        super().__init__(
            f"FotMob bloqueó la conexión (status: {status}). "
            f"Primeros 200 chars de la respuesta: {content_preview}"
        )

class FotMobParseError(Exception):
    """Raised when the FotMob response is not valid JSON."""
    def __init__(self, raw):
        super().__init__(
            f"La respuesta de FotMob no es JSON válido. Contenido crudo: {raw}"
        )

class FotMobTimeoutError(Exception):
    """Raised when a single FotMob request exceeds the configured timeout."""
    def __init__(self, url):
        super().__init__(f"Timeout al hacer request a: {url}")

class TransfermarktConnectionError(Exception):
    """Raised when Transfermarkt blocks the request or doesn't respond."""
    def __init__(self, url, detail):
        super().__init__(
            f"Transfermarkt no respondió a {url} ({detail}). "
            "Puede ser un bloqueo por IP (nube/datacenter): probar más tarde o desde otra red."
        )

class ThreeSixFiveScoresConnectionError(Exception):
    """Raised when 365Scores blocks the request or doesn't respond."""
    def __init__(self, detail):
        super().__init__(f"365Scores no respondió ({detail}). Probar más tarde o desde otra red.")

class FbrefConnectionError(Exception):
    """Raised when Cloudflare doesn't let the browser through to FBRef."""
    def __init__(self, url):
        super().__init__(f"Cloudflare bloqueó el acceso a {url}. Probar más tarde o desde otra red.")

class DataFactoryConnectionError(Exception):
    """Raised when the DataFactory server doesn't respond."""
    def __init__(self, detail):
        super().__init__(f"El servidor de DataFactory no respondió: {detail}")

class FotMobSeasonNotAvailable(Exception):
    """Raised when FotMob doesn't publish a player's stats for that season."""
    def __init__(self, season, competition):
        super().__init__(
            f"FotMob solo publica las stats de la última temporada del jugador, no las de {competition} {season}. "
            "El mapa de tiros sí está disponible con get_player_shotmap()."
        )

class SofaScoreConnectionError(Exception):
    """Raised when SofaScore blocks the request (bot-detection challenge)."""
    def __init__(self, error_payload):
        super().__init__(
            f"SofaScore bloqueó la conexión: {error_payload}. "
            "Puede ser un bloqueo temporal o de reputación de IP (datacenter/cloud); "
            "probar desde otra red o más tarde.\n"
            f"SofaScore blocked the request: {error_payload}. "
            "May be a temporary block or IP reputation issue (datacenter/cloud); "
            "try from a different network or later."
        )

