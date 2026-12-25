"""Run bounded text-only ACP dispatch for authenticated Zulip commands."""

import asyncio
import json
import os
import pwd
import re
import signal
from contextlib import suppress
from pathlib import Path
from tempfile import TemporaryDirectory
from textwrap import indent

DISPATCH_MODELS = {
    'claude': ('opus', 'opus', 'Claude personal'),
    'codex': ('gpt-6.2-sol', 'gpt-6.2-sol', 'Codex'),
    'devin': ('swe-2.1', 'swe-2-1-medium', 'Devin'),
    'kirocrew': ('codex/gpt-6.2-sol', 'codex/gpt-6.2-sol', 'KiroCrew Lab'),
    'omp': ('magpie/codex/gpt-6.2-sol', 'magpie/codex/gpt-6.2-sol', 'OMP'),
}


async def dispatch_text(agent: str, prompt: str) -> str:
    _, resolved_model, label = DISPATCH_MODELS[agent]
    home = Path.home()
    launcher = home / '.agents/skills/acpx-dispatch/acpx-dispatch'
    local_bin = home / '.local/bin'
    with TemporaryDirectory(prefix='nanobot-zulip-acp-') as folder:
        if agent == 'claude':
            argv = (
                '/bin/zsh', '-lic',
                'exec claude --restricted --strict-mcp-config --tools "" --no-session-persistence '
                '--model opus --output-format json -p "$1"', 'zulip-claude', prompt,
            )
        elif agent == 'kirocrew':
            release = Path((home / '.local/share/kirocrew/dashboard-5579/active-release').read_text().strip())
            source = Path(folder) / 'task.md'
            source.write_text(prompt, encoding='utf-8')
            argv = (
                str(local_bin / 'mise'), 'exec', '--', str(release / 'venv/bin/python'),
                str(Path(__file__).with_name('kirocrew_lab.py').resolve()), str(source),
            )
        else:
            model, _, _ = DISPATCH_MODELS[agent]
            source = Path(folder) / 'task.md'
            source.write_text(prompt, encoding='utf-8')
            argv = (
                str(local_bin / 'mise'), '-C', str(launcher.parent), 'exec', '--', str(launcher),
                'run', '--agent', agent, '--model', model, '--profile', 'persona-text',
                '--lifecycle', 'fresh', '--timeout', '90', '--format', 'json',
                '--cwd', folder, '--prompt-file', str(source),
            )
        process = await asyncio.create_subprocess_exec(
            *argv,
            cwd=folder,
            env={
                'HOME': str(home), 'USER': pwd.getpwuid(os.getuid()).pw_name,
                'PATH': f'{local_bin}:{home / ".bun/bin"}:/opt/homebrew/bin:/usr/bin:/bin',
            },
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
            start_new_session=True,
        )
        try:
            async with asyncio.timeout(180):
                stdout, _ = await process.communicate()
        finally:
            if process.returncode is None:
                with suppress(ProcessLookupError):
                    os.killpg(process.pid, signal.SIGKILL)
                await process.wait()
        if process.returncode:
            raise ValueError('dispatcher exited unsuccessfully')
    receipt = json.loads(stdout)
    if agent == 'claude':
        if receipt.get('is_error') is not False:
            raise ValueError('invalid Claude receipt')
        session = receipt.get('session_id')
        reply = receipt['result'].strip()
    elif agent == 'kirocrew':
        if receipt.get('model') != resolved_model:
            raise ValueError('invalid KiroCrew Lab model')
        session = receipt.get('session_id')
        reply = receipt['result'].strip()
    else:
        if (
            receipt.get('ok') is not True or receipt.get('agent') != agent
            or receipt.get('model') != resolved_model or receipt.get('profile') != 'persona-text'
        ):
            raise ValueError('invalid ACP receipt')
        session = receipt.get('session')
        reply = ''.join(
            event['params']['update']['content']['text']
            for event in receipt['messages']
            if event.get('method') == 'session/update'
            and event.get('params', {}).get('update', {}).get('sessionUpdate') == 'agent_message_chunk'
            and event['params']['update'].get('content', {}).get('type') == 'text'
        ).strip()
    if not isinstance(session, str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,100}', session):
        raise ValueError('invalid dispatch session')
    if not reply:
        raise ValueError('missing agent reply')
    if len(reply) > 3000:
        reply = reply[:3000] + '\n[回覆已截斷]'
    return f'{label} `{resolved_model}` 已完成。派送 `{session}`。\n\n{indent(reply, "    ", lambda _: True)}'
