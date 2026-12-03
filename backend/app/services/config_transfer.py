"""Explicit configuration allowlist; no integration or community data."""
import hashlib
import json
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from backend.app.services.economy_rewards import EconomyRules, load_rules, save_rules
from backend.app.services.builtin_chat_commands import (SPECS, load_builtin_commands, validate_builtin, save_builtin, lock_command_namespace)
from backend.app.models.chat_command import ChatCommand
from backend.app.api.chat_commands import CommandInput, BuiltinCommandInput, apply_input, pack
from backend.app.services.custom_chat_commands import normalized_name

class CustomConfig(CommandInput):
    model_config = ConfigDict(extra='forbid', strict=True)

class BuiltinConfig(BuiltinCommandInput):
    model_config = ConfigDict(extra='forbid', strict=True)

class Transfer(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    schema_version: Literal[1]
    economy: EconomyRules
    builtins: dict[str, BuiltinConfig] = Field(max_length=7)
    commands: list[CustomConfig] = Field(max_length=200)


def snapshot(db, tenant):
    builtins = {key: {k: v for k,v in config.items() if k in BuiltinConfig.model_fields} for key,config in load_builtin_commands(db, tenant).items()}
    rows = db.query(ChatCommand).filter_by(streamer_id=tenant).order_by(ChatCommand.name).limit(201).all()
    return Transfer(schema_version=1, economy=load_rules(db, tenant), builtins=builtins,
        commands=[CustomConfig.model_validate({k:v for k,v in pack(row).items() if k != 'id'}) for row in rows])


def preview_token(tenant, before, incoming):
    content = json.dumps([tenant,before.model_dump(mode='json'),incoming.model_dump(mode='json')],sort_keys=True,separators=(',',':'))
    return hashlib.sha256(content.encode()).hexdigest()


def apply_merge(db, tenant, incoming):
    # Caller holds tenant lock and owns commit/rollback. Never delete target records.
    if set(incoming.builtins) != set(SPECS):
        raise ValueError('All supported built-in command keys must be present.')
    names = [normalized_name(c.name) for c in incoming.commands]
    if len(set(names)) != len(names):
        raise ValueError('Duplicate custom command names.')
    if load_rules(db, tenant) != incoming.economy:
        save_rules(db, tenant, incoming.economy)
        db.flush()
    for key, data in incoming.builtins.items():
        current_builtin = load_builtin_commands(db, tenant)[key]
        if {k:v for k,v in current_builtin.items() if k in BuiltinConfig.model_fields} == data.model_dump():
            continue
        cfg = validate_builtin(db, tenant, key, data.model_dump())
        save_builtin(db, tenant, key, cfg)
        db.flush()
    for name, data in zip(names,incoming.commands):
        current = db.query(ChatCommand).filter_by(streamer_id=tenant,name=name).first()
        if current is not None and {k:v for k,v in pack(current).items() if k != "id"} == data.model_dump():
            continue
        result = apply_input(db, tenant, current, data)
        db.add(result)
        db.flush()


def changes(before, after):
    old = {normalized_name(c.name):c for c in before.commands}
    new = {normalized_name(c.name):c for c in after.commands}
    return {'economy_changed':before.economy != after.economy,
        'builtins_changed':sorted(k for k in before.builtins if before.builtins[k]!=after.builtins.get(k)),
        'commands_added':sorted(k for k in new if k not in old),
        'commands_updated':sorted(k for k in new if k in old and new[k]!=old[k]),
        'commands_retained':sorted(k for k in old if k not in new)}
