
from sqlalchemy.orm import Session
from app.database import Provider

INITIAL_PROVIDERS = [
    {
        "name": "Slack",
        "category": "Communication",
        "description": "Connect AI agents to Slack workspaces and messaging features.",
        "documentation_url": "https://docs.slack.dev/authentication/installing-with-oauth/"
    },
    {
        "name": "GitHub",
        "category": "Developer Tools",
        "description": "Connect AI agents to repositories, issues and pull requests.",
        "documentation_url": "https://docs.github.com/en/apps/oauth-apps"
    },
    {
        "name": "Google Drive",
        "category": "Productivity",
        "description": "Connect AI agents to files and documents in Google Drive.",
        "documentation_url": "https://developers.google.com/identity/protocols/oauth2"
    },
    {
        "name": "Notion",
        "category": "Productivity",
        "description": "Connect AI agents to Notion pages and databases.",
        "documentation_url": "https://developers.notion.com/docs/authorization"
    }
]

def seed_providers(db: Session):
    for item in INITIAL_PROVIDERS:
        exists = (
            db.query(Provider)
            .filter(Provider.name == item["name"])
            .first()
        )

        if not exists:
            db.add(Provider(**item))

    db.commit()

def search_providers(db: Session, query: str = ""):
    results = db.query(Provider)

    if query:
        results = results.filter(
            Provider.name.ilike(f"%{query}%")
        )

    return results.order_by(Provider.name).all()

def get_provider(db: Session, name: str):
    return (
        db.query(Provider)
        .filter(Provider.name.ilike(name))
        .first()
    )