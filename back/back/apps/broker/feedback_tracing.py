"""Export message and conversation feedback without blocking API writes."""

import logging
import os

from lmnr import Laminar

logger = logging.getLogger(__name__)
_initialized = False


def _feedback_fields(data):
    """Keep only the widget's known feedback fields, not arbitrary client JSON."""
    if not isinstance(data, dict):
        return {}
    selected = {}
    if type(data.get("thumb_value")) is bool or data.get("thumb_value") in (
        "positive",
        "negative",
    ):
        selected["thumb_value"] = data["thumb_value"]
    for field in ("star_rating", "star_rating_max"):
        if type(data.get(field)) is int:
            selected[field] = data[field]
    comment = data.get("feedback_comment")
    if isinstance(comment, str):
        selected["feedback_comment"] = comment[:2000]
    reasons = data.get("feedback_comment_selection")
    if isinstance(reasons, list):
        selected["feedback_comment_selection"] = [
            reason[:100] for reason in reasons[:10] if isinstance(reason, str)
        ]
    return selected


def _initialize_laminar(laminar, key):
    """Initialize Laminar once, retaining ActiveSeed's optional connection settings."""
    global _initialized
    if _initialized:
        return
    options = {"project_api_key": key, "instruments": set()}
    if os.getenv("LMNR_BASE_URL"):
        options["base_url"] = os.environ["LMNR_BASE_URL"]
    for env_name, option_name in (
        ("LMNR_HTTP_PORT", "http_port"),
        ("LMNR_GRPC_PORT", "grpc_port"),
    ):
        if os.getenv(env_name):
            options[option_name] = int(os.environ[env_name])
    laminar.initialize(**options)
    _initialized = True


def send_feedback_to_laminar(feedback):
    """Export a saved ActiveSeed message-feedback event without blocking the API."""
    key = os.getenv("LMNR_PROJECT_API_KEY")
    if not key:
        return
    try:
        messages = [
            message
            for message in (feedback.message_source, feedback.message_target)
            if message
        ]
        sessions = {
            message.conversation.platform_conversation_id for message in messages
        }
        if len(sessions) != 1:
            return
        _initialize_laminar(Laminar, key)
        with Laminar.start_as_current_span(
            name="active_seed.user_feedback",
            input=_feedback_fields(feedback.feedback_data),
            session_id=str(next(iter(sessions))),
        ):
            Laminar.set_span_attributes({"feedback.id": str(feedback.pk)})
    except Exception:  # noqa: BLE001 - observability must never break persisted feedback
        logger.warning("Unable to export ActiveSeed feedback to Laminar")


def send_conversation_feedback_to_laminar(feedback):
    """Export opt-in conversation feedback without making observability a write dependency."""
    key = os.getenv("LMNR_PROJECT_API_KEY")
    if not key:
        return
    try:
        # Keep the canonical lazy import for optional telemetry and its unit tests.
        from lmnr import Laminar as ConversationLaminar

        _initialize_laminar(ConversationLaminar, key)
        with ConversationLaminar.start_as_current_span(
            name="internal_tester_feedback",
            session_id=str(feedback.conversation.platform_conversation_id),
            input=feedback.comment or None,
            tags=feedback.tags or None,
        ):
            ConversationLaminar.set_span_attributes(
                {
                    "lmnr.span.type": "feedback",
                    "feedback.source": "diagnostic_grid_v1",
                    "feedback.tags": feedback.tags,
                    "feedback.comment": feedback.comment,
                }
            )
    except Exception:  # noqa: BLE001 - telemetry must never fail an API write
        logger.warning("Unable to export conversation feedback to Laminar")
