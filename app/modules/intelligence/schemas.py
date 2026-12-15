from pydantic import BaseModel


class WatchlistItemCreate(BaseModel):
    asset_id: str
    notes: str | None = None


class WatchlistItemOut(BaseModel):
    id: str
    asset_id: str
    asset_name: str
    asset_type: str
    notes: str | None
    current_price: str | None
    created_at: str


class AssetInsightOut(BaseModel):
    asset_id: str
    asset_name: str | None = None
    generated_at: str
    summary: str
    sentiment_tag: str | None
    similar_assets: list[dict]


class NewsFeedItemOut(BaseModel):
    asset_id: str
    asset_name: str
    title: str
    url: str
    published_at: str


class GeneralNewsDigestOut(BaseModel):
    generated_at: str
    summary: str
    headline_count: int


class GeneralNewsItemOut(BaseModel):
    scope: str
    title: str
    url: str
    published_at: str


class GeneralNewsOut(BaseModel):
    digest: GeneralNewsDigestOut | None
    headlines: list[GeneralNewsItemOut]


class GoalAssessmentOut(BaseModel):
    id: str
    goal_id: str
    generated_at: str
    metrics_snapshot: dict
    ai_narrative: dict
