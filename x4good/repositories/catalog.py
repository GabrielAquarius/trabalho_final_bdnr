"""Nós de apoio: tópicos, hashtags, localizações e anúncios (Advertisement)."""

from __future__ import annotations

from typing import Any

from ..db import Graph
from ..errors import NotFound
from .users import require_users


def list_topics(graph: Graph) -> list[dict]:
    return graph.read(
        """
        MATCH (t:Topic)
        RETURN t {.id, .name} AS topic,
               COUNT { (t)<-[:INTERESTED_IN]-() } AS interested_users,
               COUNT { (t)<-[:HAS_TOPIC]-(:Post) } AS posts
        ORDER BY interested_users DESC, t.name
        """
    )


def list_hashtags(graph: Graph, limit: int = 50) -> list[dict]:
    return graph.read(
        """
        MATCH (h:Hashtag)
        RETURN h {.id, .name} AS hashtag, COUNT { (h)<-[:HAS_HASHTAG]-() } AS posts
        ORDER BY posts DESC, h.name LIMIT $limit
        """,
        limit=limit,
    )


def create_location(graph: Graph, data: dict[str, Any]) -> dict:
    return graph.write_one(
        """
        CREATE (l:Location {id: randomUUID(), name: $name, city: $city, country: $country,
                            coordinates: CASE WHEN $latitude IS NULL OR $longitude IS NULL THEN null
                                         ELSE point({latitude: $latitude, longitude: $longitude}) END,
                            created_at: datetime()})
        RETURN l {.id, .name, .city, .country, .coordinates} AS location
        """,
        **{"city": None, "country": None, "latitude": None, "longitude": None, **data},
    )["location"]


def list_locations(graph: Graph) -> list[dict]:
    return graph.read(
        """
        MATCH (l:Location)
        RETURN l {.id, .name, .city, .country, .coordinates} AS location,
               COUNT { (l)<-[:LOCATED_IN]-(:User) } AS users
        ORDER BY l.name
        """
    )


def nearby_users(graph: Graph, location_id: str, radius_km: float = 50, limit: int = 50) -> list[dict]:
    """Usuários localizados num raio (km) em torno de uma localização (distância geográfica)."""
    rows = graph.read(
        """
        MATCH (center:Location {id: $location_id})
        MATCH (u:User)-[:LOCATED_IN]->(l:Location)
        WHERE center.coordinates IS NOT NULL AND l.coordinates IS NOT NULL
          AND point.distance(center.coordinates, l.coordinates) <= $radius_m
        RETURN u {.id, .username, .name} AS user, l.name AS location,
               round(point.distance(center.coordinates, l.coordinates) / 1000.0, 1) AS distance_km
        ORDER BY distance_km LIMIT $limit
        """,
        location_id=location_id, radius_m=radius_km * 1000, limit=limit,
    )
    return rows


# ---------------------------------------------------------------------------
# Anúncios (conteúdo patrocinado)
# ---------------------------------------------------------------------------

def create_ad(graph: Graph, data: dict[str, Any]) -> dict:
    """O anúncio aponta para os tópicos e localizações que segmentam o público (TARGETS)."""
    return graph.write_one(
        """
        CREATE (ad:Advertisement {id: randomUUID(), advertiser: $advertiser, title: $title,
                                  text: $text, url: $url, budget: $budget, active: true,
                                  created_at: datetime()})
        WITH ad
        CALL (ad) {
          UNWIND $topics AS topic_name
          MERGE (t:Topic {name: toLower(trim(topic_name))})
            ON CREATE SET t.id = randomUUID(), t.created_at = datetime()
          MERGE (ad)-[:TARGETS]->(t)
        }
        CALL (ad) {
          UNWIND $location_ids AS location_id
          MATCH (l:Location {id: location_id})
          MERGE (ad)-[:TARGETS]->(l)
        }
        RETURN ad {.*, topics: [(ad)-[:TARGETS]->(t:Topic) | t.name],
                   locations: [(ad)-[:TARGETS]->(l:Location) | l.name]} AS ad
        """,
        **{"url": None, "budget": 0.0, "topics": [], "location_ids": [], **data},
    )["ad"]


def list_ads(graph: Graph) -> list[dict]:
    return graph.read(
        """
        MATCH (ad:Advertisement)
        RETURN ad {.id, .advertiser, .title, .active, .budget} AS ad,
               COUNT { (ad)<-[:VIEWED]-() } AS impressions,
               COUNT { (ad)<-[:VIEWED {clicked: true}]-() } AS clicks
        ORDER BY ad.created_at DESC
        """
    )


def record_ad_view(graph: Graph, user_id: str, ad_id: str, clicked: bool = False) -> dict:
    require_users(graph, user_id)
    row = graph.write_one(
        """
        MATCH (u:User {id: $user_id}), (ad:Advertisement {id: $ad_id})
        MERGE (u)-[r:VIEWED]->(ad)
          ON CREATE SET r.first_at = datetime(), r.count = 0, r.clicked = false
        SET r.count = r.count + 1, r.timestamp = datetime(), r.clicked = r.clicked OR $clicked
        RETURN r.count AS count, r.clicked AS clicked
        """,
        user_id=user_id, ad_id=ad_id, clicked=clicked,
    )
    if row is None:
        raise NotFound("anúncio não encontrado")
    return row
