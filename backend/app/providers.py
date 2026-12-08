from sqlalchemy.orm import Session

from app.database import Provider

from app.guides.registry import (
    list_registered_providers,
    get_provider_config,
)


INITIAL_PROVIDERS = [
    {
        "name": provider["name"],
        "category": provider["category"],
        "description": provider["description"],
        "documentation_url": (
            provider["documentation_url"]
        ),
    }

    for provider in list_registered_providers()
]


def seed_providers(db: Session):

    for item in INITIAL_PROVIDERS:

        existing = db.query(Provider).filter(
            Provider.name.ilike(item["name"])
        ).first()

        if existing:

            existing.category = item["category"]

            existing.description = (
                item["description"]
            )

            existing.documentation_url = (
                item["documentation_url"]
            )

        else:
            db.add(Provider(**item))

    db.commit()


def search_providers(
    db: Session,
    query: str = "",
):

    result = db.query(Provider)

    if query.strip():

        config = get_provider_config(query)

        if config:
            query = config["name"]

        result = result.filter(
            Provider.name.ilike(
                f"%{query}%"
            )
        )

    return result.order_by(
        Provider.name
    ).all()


def get_provider(
    db: Session,
    name: str,
):

    config = get_provider_config(name)

    if config:
        name = config["name"]

    return db.query(Provider).filter(
        Provider.name.ilike(name)
    ).first()