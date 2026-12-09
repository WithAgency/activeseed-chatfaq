"""Export selected ActiveSeed feedback as a separate Laminar session trace."""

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


def send_feedback_to_laminar(feedback):
    """Export a saved feedback event without blocking the user's API on failure."""
    global _initialized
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
        if not _initialized:
            options = {"project_api_key": key, "instruments": set()}
            if os.getenv("LMNR_BASE_URL"):
                options["base_url"] = os.environ["LMNR_BASE_URL"]
            for env_name, option_name in (
                ("LMNR_HTTP_PORT", "http_port"),
                ("LMNR_GRPC_PORT", "grpc_port"),
            ):
                if os.getenv(env_name):
                    options[option_name] = int(os.environ[env_name])
            Laminar.initialize(**options)
            _initialized = True
        with Laminar.start_as_current_span(
            name="active_seed.user_feedback",
            input=_feedback_fields(feedback.feedback_data),
            session_id=str(next(iter(sessions))),
        ):
            Laminar.set_span_attributes({"feedback.id": str(feedback.pk)})
    except Exception:  # noqa: BLE001 - observability must never break persisted feedback
        # Logging exception details could expose the endpoint or key.
        logger.warning("Unable to export ActiveSeed feedback to Laminar")
