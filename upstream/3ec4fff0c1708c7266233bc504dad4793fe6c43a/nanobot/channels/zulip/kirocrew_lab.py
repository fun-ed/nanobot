"""Run one Zulip text prompt in the KiroCrew confined OMP Lab."""

import asyncio
import json
import shutil
import sys
from contextlib import aclosing
from pathlib import Path

from kiro_crew.acp.harness.omp import validate_text_prompt
from kiro_crew.acp.harness.omp_profiles import load_omp_profile
from kiro_crew.acp.omp_lab_session import open_omp_lab_session
from kiro_crew.acp.types import EVENT_COMPLETE, EVENT_PERMISSION_REQUEST, EVENT_TEXT_CHUNK
from kiro_crew.agent_sdk.backends import ACP_BACKEND_OMP
from kiro_crew.agent_sdk.drivers.acp import build_acp_provider


async def main() -> None:
    prompt = Path(sys.argv[1]).read_text(encoding='utf-8')
    validate_text_prompt({'prompt': [{'type': 'text', 'text': prompt}]})
    profile = load_omp_profile(Path.home() / '.omp', 'default')
    model = 'codex/gpt-6.2-sol'
    bun = shutil.which('bun')
    if bun is None:
        raise RuntimeError('KiroCrew Lab requires Bun')
    async with open_omp_lab_session(
        bun=Path(bun).resolve(strict=True), upstream=profile.upstream,
        credential=profile.credential, model=model, profile=profile,
        allow_bash=False, managed_runtime=True,
    ) as client:
        provider = build_acp_provider(
            acp_backend=ACP_BACKEND_OMP, work_dir=client._work_dir, omp_lab_client=client,
        )
        await provider.start()
        chunks = []
        stop_reason = None
        async with aclosing(provider.stream(prompt, timeout=85, allow_image=False)) as events:
            async for event in events:
                if event.kind == EVENT_PERMISSION_REQUEST:
                    await provider.reject_tool(event.request_id)
                    raise RuntimeError('Unexpected tool permission request from text-only Lab')
                if event.kind == EVENT_TEXT_CHUNK:
                    chunks.append(event.text)
                elif event.kind == EVENT_COMPLETE:
                    stop_reason = event.stop_reason
        if stop_reason != 'end_turn' or not chunks:
            raise RuntimeError('KiroCrew Lab did not complete a text turn')
        session = client._session_id
    print(json.dumps({'session_id': session, 'result': ''.join(chunks), 'model': model}))


if __name__ == '__main__':
    asyncio.run(main())
