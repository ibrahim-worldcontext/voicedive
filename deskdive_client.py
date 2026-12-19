"""Tiny MCP (line-delimited JSON-RPC over stdio) client for DeskDive."""
from __future__ import annotations

import asyncio
import json
import subprocess
from pathlib import Path

DESKDIVE_EXE = Path.home() / ".deskdive" / "bin" / "deskdive.exe"


class DeskDive:
    def __init__(self, exe: Path = DESKDIVE_EXE):
        self.exe = exe
        self.proc: asyncio.subprocess.Process | None = None
        self._id = 0
        self._pending: dict[int, asyncio.Future] = {}
        self._reader: asyncio.Task | None = None
        self._lock = asyncio.Lock()

    @property
    def available(self) -> bool:
        return self.exe.exists()

    async def start(self) -> None:
        self.proc = await asyncio.create_subprocess_exec(
            str(self.exe), "mcp",
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW,
            limit=64 * 1024 * 1024,
        )
        self._reader = asyncio.create_task(self._read_loop())
        await self._request("initialize", {
            "protocolVersion": "2025-06-18", "capabilities": {},
            "clientInfo": {"name": "voicedive", "version": "0.1"},
        })
        await self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})


    async def _send(self, msg: dict) -> None:
        assert self.proc and self.proc.stdin
        self.proc.stdin.write((json.dumps(msg) + "\n").encode())
        await self.proc.stdin.drain()

    async def _read_loop(self) -> None:
        assert self.proc and self.proc.stdout
        while line := await self.proc.stdout.readline():
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                continue
            fut = self._pending.pop(msg.get("id"), None)
            if fut and not fut.done():
                fut.set_result(msg)
        for fut in self._pending.values():
            if not fut.done():
                fut.set_exception(ConnectionError("DeskDive exited"))
        self._pending.clear()

    async def _request(self, method: str, params: dict, timeout: float = 30) -> dict:
        self._id += 1
        rid = self._id
        fut = asyncio.get_running_loop().create_future()
        self._pending[rid] = fut
        await self._send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
        msg = await asyncio.wait_for(fut, timeout)
        if "error" in msg:
            raise RuntimeError(msg["error"].get("message", str(msg["error"])))
        return msg.get("result", {})

    async def list_tools(self) -> list[str]:
        res = await self._request("tools/list", {})
        return [t["name"] for t in res.get("tools", [])]

    async def call(self, tool: str, args: dict) -> dict:
        async with self._lock:
            res = await self._request("tools/call", {"name": tool, "arguments": args})
        texts = [c.get("text", "") for c in res.get("content", []) if c.get("type") == "text"]
        return {"is_error": bool(res.get("isError")), "text": "\n".join(texts)}

    async def click(self, query: str | None = None, x: float | None = None,
                    y: float | None = None) -> dict:
        target = {"query": query} if query else {"point": {"x": x, "y": y}}
        try:
            if self.proc is None or self.proc.returncode is not None:
                await self.start()
            await self.call("session_resume", {})  # shows DeskDive's bar only while clicking
            res = await self.call("desktop_act", {"action": {"click": {
                "target": target, "button": "left", "count": 1}}})
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "summary": f"Click failed: {e}"}
        finally:
            try:
                await self.call("session_stop", {})  # hide DeskDive's bar again
            except Exception:  # noqa: BLE001
                pass
        label = f"“{query}”" if query else f"({x:.2f}, {y:.2f})"
        if res["is_error"]:
            return {"ok": False, "summary": f"Couldn't click {label}", "detail": res["text"][:500]}
        return {"ok": True, "summary": f"Clicked {label}", "detail": res["text"][:500]}

    async def close(self) -> None:
        if self.proc and self.proc.returncode is None:
            try:
                await asyncio.wait_for(self.call("session_stop", {}), 3)
            except Exception:  # noqa: BLE001
                pass
            self.proc.kill()
        if self._reader:
            self._reader.cancel()
