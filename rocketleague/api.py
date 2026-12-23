from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional

import aiohttp
import logging


STARTGG_API_URL = "https://api.start.gg/gql/alpha"
STARTGG_WEB_URL = "https://www.start.gg"
ROCKET_LEAGUE_GAME_NAME = "Rocket League"

log = logging.getLogger("red.sick-cogs.RocketLeague.startgg")


class StartGGError(RuntimeError):
    """A safe provider error with optional command-layer setup guidance."""

    def __init__(self, message: str, *, setup_command: Optional[str] = None):
        super().__init__(message)
        self.setup_command = setup_command


@dataclass(frozen=True)
class RLCSStanding:
    placement: int
    entrant_id: Optional[int]
    entrant_name: str
    is_final: Optional[bool]
    record: Optional[dict]
    provider_points: Optional[float]


@dataclass(frozen=True)
class RLCSEvent:
    id: int
    name: str
    start_at: Optional[int]
    entrants: Optional[int]
    entrant_size_min: Optional[int]
    state: Optional[int]
    slug: Optional[str]
    standings: tuple[RLCSStanding, ...]
    is_online: Optional[bool] = None


@dataclass(frozen=True)
class RLCSTournament:
    id: int
    name: str
    slug: str
    start_at: Optional[int]
    end_at: Optional[int]
    is_online: bool
    city: Optional[str]
    state: Optional[str]
    country: Optional[str]
    tournament_state: Optional[int]
    registration_closes_at: Optional[int]
    registration_open: Optional[bool]
    image_url: Optional[str]
    events: tuple[RLCSEvent, ...]

    @property
    def url(self) -> str:
        return f"{STARTGG_WEB_URL}/{self.slug.lstrip('/')}"


@dataclass(frozen=True)
class RocketLeagueLeague:
    id: int
    name: str
    slug: str
    tournaments: tuple[RLCSTournament, ...]

    @property
    def url(self) -> str:
        return f"{STARTGG_WEB_URL}/{self.slug.lstrip('/')}"


class StartGGClient:
    """Small provider client limited to the public start.gg GraphQL API."""

    def __init__(self, session: aiohttp.ClientSession, token: str):
        self.session = session
        self.token = token
        self._rocket_league_game_id: Optional[int] = None

    async def _query(self, query: str, variables: Dict[str, Any]) -> Dict[str, Any]:
        headers = {"Authorization": f"Bearer {self.token}"}
        try:
            async with self.session.post(
                STARTGG_API_URL,
                allow_redirects=False,
                headers=headers,
                json={"query": query, "variables": variables},
            ) as response:
                try:
                    payload = await response.json(content_type=None)
                except ValueError:
                    payload = {}
                if response.status in {401, 403}:
                    raise StartGGError("start.gg rejected the configured API token.")
                if response.status == 429:
                    raise StartGGError("start.gg is rate limiting requests. Try again shortly.")
                if response.status >= 500:
                    raise StartGGError("start.gg is temporarily unavailable.")
                if response.status != 200:
                    errors = payload.get("errors") or [] if isinstance(payload, dict) else []
                    messages = [
                        str(error.get("message") or "")[:300]
                        for error in errors
                        if isinstance(error, dict) and error.get("message")
                    ]
                    if messages:
                        log.warning(
                            "start.gg HTTP %s GraphQL error: %s",
                            response.status,
                            " | ".join(messages),
                        )
                        raise StartGGError(f"start.gg rejected that request: {messages[0]}")
                    message = (
                        str(payload.get("message") or "")[:300]
                        if isinstance(payload, dict)
                        else ""
                    )
                    if message:
                        log.warning(
                            "start.gg HTTP %s error: %s", response.status, message
                        )
                        raise StartGGError(f"start.gg rejected that request: {message}")
                    raise StartGGError(
                        f"start.gg could not complete that request (HTTP {response.status})."
                    )
        except StartGGError:
            raise
        except (aiohttp.ClientError, TimeoutError) as exc:
            raise StartGGError("Could not reach start.gg. Try again shortly.") from exc

        if payload.get("errors"):
            errors = payload.get("errors") or []
            messages = [
                str(error.get("message") or "")[:300]
                for error in errors
                if isinstance(error, dict) and error.get("message")
            ]
            if messages:
                log.warning("start.gg GraphQL error: %s", " | ".join(messages))
                raise StartGGError(f"start.gg rejected that request: {messages[0]}")
            raise StartGGError("start.gg could not complete that request.")
        data = payload.get("data")
        if not isinstance(data, dict):
            raise StartGGError("start.gg returned an unexpected response.")
        return data

    async def rocket_league_game_id(self) -> int:
        if self._rocket_league_game_id is not None:
            return self._rocket_league_game_id

        data = await self._query(
            """
            query RocketLeagueGame {
              videogames(query: {filter: {name: "Rocket League"}, perPage: 10}) {
                nodes { id name }
              }
            }
            """,
            {},
        )
        nodes = ((data.get("videogames") or {}).get("nodes") or [])
        for node in nodes:
            if str(node.get("name", "")).casefold() == ROCKET_LEAGUE_GAME_NAME.casefold():
                self._rocket_league_game_id = int(node["id"])
                return self._rocket_league_game_id
        raise StartGGError("Rocket League is not available in the start.gg game catalog.")

    async def discover_tournaments(self) -> list[RLCSTournament]:
        """Fetch the next 125 public tournaments, with Rocket League events only."""
        game_id = await self.rocket_league_game_id()
        tournaments = {}
        for page in range(1, 6):
            data = await self._query(
                """
                query DiscoverRocketLeague($games: [ID], $page: Int!) {
                  tournaments(query: {
                    page: $page, perPage: 25, sortBy: "startAt asc",
                    filter: {upcoming: true, videogameIds: $games}
                  }) {
                    pageInfo { totalPages }
                    nodes {
                      id name slug startAt endAt countryCode isOnline state
                      isRegistrationOpen registrationClosesAt eventRegistrationClosesAt
                      events(filter: {videogameId: $games}) {
                        id name slug startAt state numEntrants entrantSizeMin isOnline
                        teamRosterSize { minPlayers }
                      }
                    }
                  }
                }
                """,
                {"games": [game_id], "page": page},
            )
            connection = data.get("tournaments") or {}
            if not isinstance(connection.get("nodes"), list):
                raise StartGGError("start.gg returned an incomplete tournament schedule.")
            for node in connection["nodes"]:
                if not node or not node.get("id") or not node.get("events"):
                    continue
                tournament = self._parse_tournament(node)
                tournaments[tournament.id] = tournament
            if page >= int((connection.get("pageInfo") or {}).get("totalPages") or 1):
                break
        return list(tournaments.values())

    async def upcoming_rlcs(self, limit: int = 5) -> List[RLCSTournament]:
        game_id = await self.rocket_league_game_id()
        data = await self._query(
            """
            query UpcomingRocketLeague($gameId: ID!, $perPage: Int!) {
              tournaments(query: {
                page: 1
                perPage: $perPage
                sortBy: "startAt asc"
                filter: {upcoming: true, videogameIds: [$gameId]}
              }) {
                nodes {
                  id name slug startAt endAt isOnline city addrState countryCode state
                  registrationClosesAt eventRegistrationClosesAt isRegistrationOpen
                  images { url type }
                  events(filter: {videogameId: [$gameId]}) {
                    id name slug startAt state numEntrants entrantSizeMin
                    standings(query: {page: 1, perPage: 4}) {
                      nodes { placement isFinal setRecordWithoutByes totalPoints entrant { id name } }
                    }
                  }
                }
              }
            }
            """,
            {"gameId": game_id, "perPage": 50},
        )
        nodes = ((data.get("tournaments") or {}).get("nodes") or [])
        tournaments = [self._parse_tournament(node) for node in nodes if self._is_rlcs(node)]
        return tournaments[:limit]

    async def tournament(self, slug: str) -> Optional[RLCSTournament]:
        game_id = await self.rocket_league_game_id()
        data = await self._query(
            """
            query RocketLeagueTournament($slug: String!, $gameId: [ID]!) {
              tournament(slug: $slug) {
                id name slug startAt endAt isOnline city addrState countryCode state
                registrationClosesAt eventRegistrationClosesAt isRegistrationOpen
                images { url type }
                events(filter: {videogameId: $gameId}) {
                  id name slug startAt state numEntrants entrantSizeMin
                  standings(query: {page: 1, perPage: 4}) {
                    nodes { placement isFinal setRecordWithoutByes totalPoints entrant { id name } }
                  }
                }
              }
            }
            """,
            {"slug": normalize_tournament_slug(slug), "gameId": [game_id]},
        )
        node = data.get("tournament")
        if not isinstance(node, dict):
            return None
        events = node.get("events") or []
        if not events:
            return None
        return self._parse_tournament(node)

    async def league(self, slug: str, *, max_pages: int = 40) -> Optional[RocketLeagueLeague]:
        """Return Rocket League tournaments linked to a start.gg league."""
        game_id = await self.rocket_league_game_id()
        normalized = normalize_league_slug(slug)
        tournaments: Dict[int, RLCSTournament] = {}
        league_id = None
        league_name = None
        league_slug = normalized
        for page in range(1, max_pages + 1):
            data = await self._query(
                """
                query RocketLeagueLeague($slug: String!, $page: Int!, $gameId: [ID]!) {
                  league(slug: $slug) {
                    id name slug
                    events(query: {page: $page, perPage: 25}) {
                      pageInfo { totalPages }
                      nodes {
                        videogame { id name }
                        tournament {
                          id name slug startAt endAt isOnline city addrState countryCode state
                          registrationClosesAt eventRegistrationClosesAt isRegistrationOpen
                          images { url type }
                          events(filter: {videogameId: $gameId}) {
                            id name slug startAt state numEntrants entrantSizeMin
                            standings(query: {page: 1, perPage: 4}) {
                              nodes { placement isFinal setRecordWithoutByes totalPoints entrant { id name } }
                            }
                          }
                        }
                      }
                    }
                  }
                }
                """,
                {"slug": normalized, "page": page, "gameId": [game_id]},
            )
            node = data.get("league")
            if not isinstance(node, dict):
                return None
            league_id = int(node["id"])
            league_name = str(node.get("name") or "start.gg league")
            league_slug = str(node.get("slug") or normalized)
            connection = node.get("events") or {}
            for event in connection.get("nodes") or []:
                videogame = event.get("videogame") or {}
                if str(videogame.get("id")) != str(game_id):
                    continue
                tournament_node = event.get("tournament")
                if not isinstance(tournament_node, dict) or tournament_node.get("id") is None:
                    continue
                tournament = self._parse_tournament(tournament_node)
                tournaments[tournament.id] = tournament
            total_pages = int((connection.get("pageInfo") or {}).get("totalPages") or 1)
            if total_pages > max_pages and page == max_pages:
                raise StartGGError(
                    f"That league has more than the supported {max_pages * 25} event records."
                )
            if page >= total_pages:
                break
        if league_id is None:
            return None
        ordered = tuple(
            sorted(tournaments.values(), key=lambda item: (item.start_at or 0, item.id))
        )
        return RocketLeagueLeague(league_id, league_name or "start.gg league", league_slug, ordered)

    @staticmethod
    def _is_rlcs(node: Dict[str, Any]) -> bool:
        name = str(node.get("name") or "").casefold()
        slug = str(node.get("slug") or "").casefold()
        return "rlcs" in name or "rlcs" in slug

    @staticmethod
    def _parse_tournament(node: Dict[str, Any]) -> RLCSTournament:
        events = tuple(
            RLCSEvent(
                id=int(event["id"]),
                name=str(event.get("name") or "Rocket League"),
                start_at=_optional_int(event.get("startAt")),
                entrants=_optional_int(event.get("numEntrants")),
                entrant_size_min=_optional_int(
                    (event.get("teamRosterSize") or {}).get("minPlayers") or event.get("entrantSizeMin")
                ),
                is_online=event.get("isOnline"),
                state=_activity_state(event.get("state")),
                slug=_optional_str(event.get("slug")),
                standings=tuple(
                    RLCSStanding(
                        placement=int(standing["placement"]),
                        entrant_id=_optional_int((standing.get("entrant") or {}).get("id")),
                        entrant_name=str((standing.get("entrant") or {}).get("name") or "Unknown entrant"),
                        is_final=(
                            bool(standing.get("isFinal"))
                            if standing.get("isFinal") is not None
                            else None
                        ),
                        record=(
                            standing.get("setRecordWithoutByes")
                            if isinstance(standing.get("setRecordWithoutByes"), dict)
                            else None
                        ),
                        provider_points=_optional_float(standing.get("totalPoints")),
                    )
                    for standing in ((event.get("standings") or {}).get("nodes") or [])
                    if standing.get("placement") is not None
                ),
            )
            for event in (node.get("events") or [])
            if event.get("id") is not None
        )
        return RLCSTournament(
            id=int(node["id"]),
            name=str(node.get("name") or "Rocket League tournament"),
            slug=str(node.get("slug") or ""),
            start_at=_optional_int(node.get("startAt")),
            end_at=_optional_int(node.get("endAt")),
            is_online=bool(node.get("isOnline")),
            city=_optional_str(node.get("city")),
            state=_optional_str(node.get("addrState")),
            country=_optional_str(node.get("countryCode")),
            tournament_state=_activity_state(node.get("state")),
            registration_closes_at=(
                _optional_int(node.get("eventRegistrationClosesAt"))
                or _optional_int(node.get("registrationClosesAt"))
            ),
            registration_open=(
                bool(node.get("isRegistrationOpen"))
                if node.get("isRegistrationOpen") is not None
                else None
            ),
            image_url=next(
                (str(image.get("url")) for image in (node.get("images") or []) if image.get("url")),
                None,
            ),
            events=events,
        )


def normalize_tournament_slug(value: str) -> str:
    value = value.strip().strip("<>")
    for prefix in ("https://www.start.gg/", "https://start.gg/", "http://www.start.gg/", "http://start.gg/"):
        if value.casefold().startswith(prefix.casefold()):
            value = value[len(prefix) :]
            break
    value = value.split("?", 1)[0].split("#", 1)[0].strip("/")
    if not value.startswith("tournament/"):
        value = f"tournament/{value}"
    parts = value.split("/")
    return "/".join(parts[:2])


def normalize_league_slug(value: str) -> str:
    value = value.strip().strip("<>")
    for prefix in ("https://www.start.gg/", "https://start.gg/"):
        if value.casefold().startswith(prefix.casefold()):
            value = value[len(prefix) :]
            break
    value = value.split("?", 1)[0].split("#", 1)[0].strip("/")
    if not value.startswith("league/"):
        value = f"league/{value}"
    return "/".join(value.split("/")[:2])


def _activity_state(value: Any) -> Optional[int]:
    return {"CREATED": 1, "ACTIVE": 2, "COMPLETED": 3, "CANCELLED": 3}.get(
        str(value), _optional_int(value)
    )


def _optional_int(value: Any) -> Optional[int]:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _optional_float(value: Any) -> Optional[float]:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _optional_str(value: Any) -> Optional[str]:
    text = str(value).strip() if value is not None else ""
    return text or None
