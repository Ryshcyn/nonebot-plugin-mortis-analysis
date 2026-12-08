from typing import Literal, Optional
from pydantic import AliasChoices, BaseModel, ConfigDict, Field


class Config(BaseModel):
    model_config = ConfigDict(extra='ignore')
    mortis_analysis_parse_notice: str = Field(default='小睦将为你解析～', max_length=200)
    mortis_analysis_notice_mode: Literal['text', 'emoji', 'off'] = Field(
        default='text',
        validation_alias=AliasChoices('mortis_analysis_notice_mode', 'mortis_resolver_notice_mode'),
    )
    mortis_analysis_notice_emoji_id: str = Field(
        default='124',
        max_length=16,
        validation_alias=AliasChoices('mortis_analysis_notice_emoji_id', 'mortis_resolver_notice_emoji_id'),
    )
    mortis_analysis_enabled: bool = Field(
        default=True,
        validation_alias=AliasChoices('mortis_analysis_enabled', 'mortis_resolver_enabled'),
    )
    mortis_analysis_nickname: str = Field(
        default='',
        max_length=40,
        validation_alias=AliasChoices('mortis_analysis_nickname', 'mortis_resolver_nickname'),
    )
    mortis_analysis_hot_comment_count: int = Field(
        default=5,
        ge=0,
        le=10,
        validation_alias=AliasChoices('mortis_analysis_hot_comment_count', 'mortis_resolver_hot_comment_count'),
    )
    mortis_analysis_video_max_duration: int = Field(
        default=480,
        ge=1,
        le=86400,
        validation_alias=AliasChoices('mortis_analysis_video_max_duration', 'mortis_resolver_video_max_duration'),
    )
    mortis_analysis_video_max_size_mb: int = Field(
        default=80,
        ge=1,
        le=100,
        validation_alias=AliasChoices('mortis_analysis_video_max_size_mb', 'mortis_resolver_video_max_size_mb'),
    )
    mortis_analysis_dedupe_seconds: int = Field(
        default=60,
        ge=0,
        le=3600,
        validation_alias=AliasChoices('mortis_analysis_dedupe_seconds', 'mortis_resolver_dedupe_seconds'),
    )
    mortis_analysis_concurrency: int = Field(
        default=3,
        ge=1,
        le=16,
        validation_alias=AliasChoices('mortis_analysis_concurrency', 'mortis_resolver_concurrency'),
    )
    mortis_analysis_bili_ai_summary: bool = Field(
        default=True,
        validation_alias=AliasChoices('mortis_analysis_bili_ai_summary', 'mortis_resolver_bili_ai_summary'),
    )
    mortis_analysis_send_live_photo: bool = Field(
        default=True,
        validation_alias=AliasChoices('mortis_analysis_send_live_photo', 'mortis_resolver_send_live_photo'),
    )
    mortis_analysis_bili_sessdata: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices('mortis_analysis_bili_sessdata', 'mortis_resolver_bili_sessdata'),
    )
    mortis_analysis_xhs_ck: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices('mortis_analysis_xhs_ck', 'mortis_resolver_xhs_ck'),
    )
    mortis_analysis_github_token: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices('mortis_analysis_github_token', 'mortis_resolver_github_token'),
    )
    xhs_ck: Optional[str] = ''
    bili_sessdata: Optional[str] = ''
    r_global_nickname: Optional[str] = ''
    global_resolve_controller: Optional[str] = ""
