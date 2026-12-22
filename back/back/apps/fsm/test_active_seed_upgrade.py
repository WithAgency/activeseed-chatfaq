import hashlib
import importlib
import json
from unittest.mock import patch

from django.db import connection, transaction
from django.test import TestCase
from django.utils import timezone

from back.apps.broker.models import ConsumerRoundRobinQueue
from back.apps.broker.models.message import Conversation, Message
from back.apps.fsm.models import CachedFSM, FSMDefinition

upgrade = importlib.import_module("back.apps.fsm.migrations.0008_upgrade_active_seed_fsm")


class ActiveSeedFSMUpgradeTest(TestCase):
    """Keep legacy investment progress across the six-to-two-state upgrade."""

    def test_reverse_is_refused_without_predeploy_backup(self):
        """Avoid a rollback that silently leaves the new state in place."""
        with self.assertRaisesRegex(RuntimeError, "pre-deploy backup"):
            upgrade.refuse_unsafe_reverse(None, None)

    def setUp(self):
        """Create a session with investment values in its saved message."""
        self.legacy_definition = {
            "states": [{"name": "Greeting"}, {"name": "RAG"}],
            "transitions": [],
        }
        self.fsm = FSMDefinition.objects.create(
            name="active_seed_fsm", definition=self.legacy_definition
        )
        self.conversation = Conversation.objects.create(platform_conversation_id="legacy")
        self.cache = CachedFSM.objects.create(
            conversation=self.conversation,
            fsm_def=self.fsm,
            current_state={"name": "RAG", "events": ["active_seed_rag"], "initial": False},
        )
        self.progress = {
            "horizon": "moyen",
            "profile": "prudent",
            "initial_amount": 10000,
            "monthly_amount": 100,
        }
        self.message = Message.objects.create(
            conversation=self.conversation,
            sender={"type": "bot"},
            send_time=timezone.now(),
            stack=[{"state": self.progress, "payload": {"content": "Existing answer"}}],
            fsm_state="RAG",
        )

    def run_upgrade(self):
        """Invoke the data operation with the same model/alias contract as Django."""
        from django.apps import apps

        with connection.schema_editor() as editor:
            upgrade.upgrade_active_seed_fsm(apps, editor)

    def legacy_fingerprint(self):
        """Match this test fixture instead of the real production-only hash."""
        return hashlib.sha256(
            json.dumps(self.legacy_definition, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()

    def test_preserves_progress_and_is_idempotent(self):
        """Keep amounts and message text when the worker reconnects or migrates."""
        with patch.object(upgrade, "LEGACY_DEFINITION_SHA256", self.legacy_fingerprint()):
            self.run_upgrade()
            self.run_upgrade()
        self.fsm.refresh_from_db()
        self.cache.refresh_from_db()
        self.message.refresh_from_db()
        self.assertEqual(self.fsm.definition, upgrade.NEW_DEFINITION)
        self.assertEqual(self.cache.current_state, upgrade.CONVERSATION_STATE)
        self.assertEqual(self.message.fsm_state, "Conversation")
        self.assertEqual(self.message.stack[0]["state"], self.progress)
        self.assertEqual(Conversation.objects.count(), 1)
        self.assertEqual(Message.objects.count(), 1)

    def test_unknown_definition_does_not_change_anything(self):
        """Reject unknown FSM versions instead of rewriting their conversations."""
        with self.assertRaisesRegex(RuntimeError, "Unexpected active_seed_fsm FSM definition"):
            self.run_upgrade()
        self.assertEqual(CachedFSM.objects.get(pk=self.cache.pk).current_state["name"], "RAG")
        self.assertEqual(Message.objects.get(pk=self.message.pk).fsm_state, "RAG")

    def test_unknown_cached_state_does_not_change_anything(self):
        """Refuse state mappings not verified against the legacy definition."""
        self.cache.current_state = {"name": "Unsupported"}
        self.cache.save(update_fields=["current_state"])
        with (
            patch.object(upgrade, "LEGACY_DEFINITION_SHA256", self.legacy_fingerprint()),
            self.assertRaisesRegex(RuntimeError, "Unexpected cached active_seed_fsm state"),
        ):
            self.run_upgrade()
        self.assertEqual(FSMDefinition.objects.get(pk=self.fsm.pk).definition, self.legacy_definition)
        self.assertEqual(Message.objects.get(pk=self.message.pk).fsm_state, "RAG")

    def test_existing_worker_blocks_migration(self):
        """Prevent old RPC workers from serving conversations after a state switch."""
        ConsumerRoundRobinQueue.objects.create(
            rr_group_key=str(self.fsm.pk), layer_group_name="old-worker"
        )
        with (
            patch.object(upgrade, "LEGACY_DEFINITION_SHA256", self.legacy_fingerprint()),
            self.assertRaisesRegex(RuntimeError, "worker is still registered"),
        ):
            self.run_upgrade()
        self.assertEqual(CachedFSM.objects.get(pk=self.cache.pk).current_state["name"], "RAG")

    def test_new_definition_with_old_cached_state_is_rejected(self):
        """Catch partially upgraded databases rather than accepting stale sessions."""
        self.fsm.definition = upgrade.NEW_DEFINITION
        self.fsm.save(update_fields=["definition"])
        with self.assertRaisesRegex(RuntimeError, "incompatible cached states"):
            self.run_upgrade()
        self.assertEqual(CachedFSM.objects.get(pk=self.cache.pk).current_state["name"], "RAG")

    def test_many_cached_conversations_use_set_based_updates(self):
        """Prove hundreds of conversations can migrate without per-row Python loops."""
        conversations = Conversation.objects.bulk_create(
            [Conversation(platform_conversation_id=f"legacy-{i}") for i in range(500)]
        )
        CachedFSM.objects.bulk_create(
            [
                CachedFSM(
                    conversation=conversation,
                    fsm_def=self.fsm,
                    current_state={"name": "CollectInvestmentTerm", "events": [], "initial": False},
                )
                for conversation in conversations
            ]
        )
        Message.objects.bulk_create(
            [
                Message(
                    conversation=conversation,
                    sender={"type": "bot"},
                    send_time=timezone.now(),
                    stack=[{"state": self.progress, "payload": {"content": "Existing answer"}}],
                    fsm_state="CollectInvestmentTerm",
                )
                for conversation in conversations
            ]
        )
        with patch.object(upgrade, "LEGACY_DEFINITION_SHA256", self.legacy_fingerprint()):
            self.run_upgrade()
        self.assertEqual(
            CachedFSM.objects.filter(current_state__name="Conversation").count(), 501
        )
        self.assertEqual(Message.objects.filter(fsm_state="Conversation").count(), 501)

    def test_failure_after_message_update_rolls_back(self):
        """Preserve routing metadata when the definition save raises midway."""
        with (
            patch.object(upgrade, "LEGACY_DEFINITION_SHA256", self.legacy_fingerprint()),
            patch.object(FSMDefinition, "save", side_effect=RuntimeError("write failed")),
            self.assertRaisesRegex(RuntimeError, "write failed"),
            transaction.atomic(),
        ):
            self.run_upgrade()
        self.assertEqual(CachedFSM.objects.get(pk=self.cache.pk).current_state["name"], "RAG")
        self.assertEqual(Message.objects.get(pk=self.message.pk).fsm_state, "RAG")
