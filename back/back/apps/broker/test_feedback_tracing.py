"""Verify feedback export without a real Laminar service or user data."""

from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase

from back.apps.broker import feedback_tracing
from back.apps.broker.views import UserFeedbackAPIViewSet


class FeedbackTracingTests(SimpleTestCase):
    """Cover redaction, session correlation and non-blocking failures."""

    def setUp(self):
        """Ensure initialization assertions are independent of test order."""
        self.previous = feedback_tracing._initialized
        feedback_tracing._initialized = False

    def tearDown(self):
        """Restore process-level initialization state after each test."""
        feedback_tracing._initialized = self.previous

    def feedback(self, *, session="test-conversation"):
        """Create a feedback record with fake messages; never touch the DB."""
        message = SimpleNamespace(
            conversation=SimpleNamespace(platform_conversation_id=session)
        )
        return SimpleNamespace(
            pk=42,
            message_source=message,
            message_target=message,
            feedback_data={
                "thumb_value": "negative",
                "star_rating": 2,
                "star_rating_max": 5,
                "feedback_comment": "The answer was unclear",
                "feedback_comment_selection": ["Unclear"],
                "authorization": "must-not-export",
            },
        )

    def test_sends_only_selected_feedback_in_the_fsm_session(self):
        """A separate trace uses the same session ID as the FSM turn."""
        with (
            patch.dict(
                "os.environ",
                {
                    "LMNR_PROJECT_API_KEY": "test-key",
                    "LMNR_BASE_URL": "https://laminar.test",
                    "LMNR_HTTP_PORT": "443",
                    "LMNR_GRPC_PORT": "8443",
                },
            ),
            patch.object(feedback_tracing.Laminar, "initialize") as initialize,
            patch.object(
                feedback_tracing.Laminar,
                "start_as_current_span",
                return_value=nullcontext(),
            ) as span,
            patch.object(feedback_tracing.Laminar, "set_span_attributes") as attributes,
        ):
            feedback_tracing.send_feedback_to_laminar(self.feedback())
            feedback_tracing.send_feedback_to_laminar(self.feedback())

        initialize.assert_called_once_with(
            project_api_key="test-key",
            instruments=set(),
            base_url="https://laminar.test",
            http_port=443,
            grpc_port=8443,
        )
        self.assertEqual(span.call_count, 2)
        self.assertEqual(
            span.call_args.kwargs,
            {
                "name": "active_seed.user_feedback",
                "session_id": "test-conversation",
                "input": {
                    "thumb_value": "negative",
                    "star_rating": 2,
                    "star_rating_max": 5,
                    "feedback_comment": "The answer was unclear",
                    "feedback_comment_selection": ["Unclear"],
                },
            },
        )
        attributes.assert_called_with({"feedback.id": "42"})
        self.assertNotIn("must-not-export", str(span.call_args))

    def test_default_laminar_transport_when_ports_are_absent(self):
        """Do not override SDK ports when Snow does not specify them."""
        with (
            patch.dict(
                "os.environ",
                {
                    "LMNR_PROJECT_API_KEY": "test-key",
                    "LMNR_BASE_URL": "",
                    "LMNR_HTTP_PORT": "",
                    "LMNR_GRPC_PORT": "",
                },
            ),
            patch.object(feedback_tracing.Laminar, "initialize") as initialize,
            patch.object(
                feedback_tracing.Laminar,
                "start_as_current_span",
                return_value=nullcontext(),
            ),
            patch.object(feedback_tracing.Laminar, "set_span_attributes"),
        ):
            feedback_tracing.send_feedback_to_laminar(self.feedback())
        initialize.assert_called_once_with(
            project_api_key="test-key", instruments=set()
        )

    def test_no_key_or_ambiguous_conversation_skips_export(self):
        """Absent credentials and mismatched message sessions never connect."""
        feedback = self.feedback()
        with (
            patch.dict("os.environ", {"LMNR_PROJECT_API_KEY": ""}),
            patch.object(feedback_tracing.Laminar, "initialize") as initialize,
        ):
            feedback_tracing.send_feedback_to_laminar(feedback)
        initialize.assert_not_called()

        feedback.message_target = SimpleNamespace(
            conversation=SimpleNamespace(platform_conversation_id="other-conversation")
        )
        with (
            patch.dict("os.environ", {"LMNR_PROJECT_API_KEY": "test-key"}),
            patch.object(feedback_tracing.Laminar, "initialize") as initialize,
        ):
            feedback_tracing.send_feedback_to_laminar(feedback)
        initialize.assert_not_called()

    def test_export_failure_does_not_fail_feedback(self):
        """The saved feedback remains successful if Laminar is unavailable."""
        with (
            patch.dict("os.environ", {"LMNR_PROJECT_API_KEY": "test-key"}),
            patch.object(
                feedback_tracing.Laminar,
                "initialize",
                side_effect=OSError("unavailable"),
            ),
            patch.object(feedback_tracing.logger, "warning") as warning,
        ):
            self.assertIsNone(
                feedback_tracing.send_feedback_to_laminar(self.feedback())
            )
        warning.assert_called_once()

    def test_create_and_update_export_only_after_commit(self):
        """An uncommitted POST or PATCH must not produce a ghost trace."""
        feedback = self.feedback()
        serializer = MagicMock()
        serializer.save.return_value = feedback
        callbacks = []
        with (
            patch(
                "back.apps.broker.views.transaction.on_commit",
                side_effect=callbacks.append,
            ),
            patch("back.apps.broker.views.send_feedback_to_laminar") as export,
        ):
            view = UserFeedbackAPIViewSet()
            view.perform_create(serializer)
            view.perform_update(serializer)
            export.assert_not_called()
            self.assertEqual(len(callbacks), 2)
            for callback in callbacks:
                callback()
            self.assertEqual(export.call_count, 2)
            export.assert_called_with(feedback)

    def test_free_text_is_bounded_and_unknown_fields_are_ignored(self):
        """Client-supplied JSON cannot expand the trace without limit."""
        clean = feedback_tracing._feedback_fields(
            {
                "feedback_comment": "x" * 10000,
                "feedback_comment_selection": ["y" * 200] * 30,
                "unrecognized": "private",
            }
        )
        self.assertEqual(len(clean["feedback_comment"]), 2000)
        self.assertEqual(len(clean["feedback_comment_selection"]), 10)
        self.assertEqual(len(clean["feedback_comment_selection"][0]), 100)
        self.assertNotIn("unrecognized", clean)
