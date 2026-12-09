"""Move ActiveSeed's cached conversations to its two-state FSM on deploy."""

from django.db import migrations

from back.apps.fsm.migration_utils import upgrade_cached_fsm_definition

LEGACY_DEFINITION_SHA256 = "b2bc2256b1ce254551c0a4327869aff9854d7d4876bdd213554ba5c17300eccc"
LEGACY_STATES = (
    "Greeting",
    "CollectInvestmentTerm",
    "CollectInvestmentProfile",
    "CollectInvestmentAmount",
    "CollectMonthlyInvestmentAmount",
    "RAG",
)
NEW_DEFINITION = {
    "states": [
        {"initial": True, "name": "Greeting", "events": ["greet"]},
        {"initial": False, "name": "Conversation", "events": ["handle_turn"]},
    ],
    "transitions": [
        {
            "dest": "Conversation",
            "unless": [],
            "conditions": ["continue_conversation"],
            "source": "Greeting",
        },
        {
            "dest": "Conversation",
            "unless": [],
            "conditions": ["continue_conversation"],
            "source": "Conversation",
        },
    ],
}
CONVERSATION_STATE = {
    "name": "Conversation",
    "events": ["handle_turn"],
    "initial": False,
}


def upgrade_active_seed_fsm(apps, schema_editor):
    """Preserve investment data in messages while changing only FSM routing.

    The historical six-state definition and the incoming worker's two-state
    shape are product-specific; upstream's utility owns the guarded SQL
    updates and transaction so other products can supply their own mapping.
    """
    upgrade_cached_fsm_definition(
        apps,
        schema_editor,
        name="active_seed_fsm",
        legacy_fingerprint=LEGACY_DEFINITION_SHA256,
        legacy_states=LEGACY_STATES,
        definition=NEW_DEFINITION,
        cached_state=CONVERSATION_STATE,
    )


def refuse_unsafe_reverse(apps, schema_editor):
    """Reverting code does not reconstruct each session's old FSM position."""
    raise RuntimeError(
        "ActiveSeed FSM data downgrade requires a verified pre-deploy backup; "
        "refusing to report a successful but incomplete rollback"
    )


class Migration(migrations.Migration):
    """Run the product mapping in the backend's pre-deploy migration phase."""

    dependencies = [  # noqa: RUF012 - Django migration convention
        ("fsm", "0007_remove_cachedfsm_initial_conversation_metadata_and_more"),
        ("broker", "0047_conversation_fsm_state_override"),
    ]

    operations = [  # noqa: RUF012 - Django migration convention
        migrations.RunPython(upgrade_active_seed_fsm, refuse_unsafe_reverse)
    ]
