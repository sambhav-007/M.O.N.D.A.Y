"""
M.O.N.D.A.Y. — tranche 5: the desktop, the diagnostics, and the tool registry.

The branches replaced here are the ones whose keywords were widest, and the
widest of all was this pair, ~90 lines apart in `_dispatch_to_agent`:

    if any(v in cmd_lower for v in ["screen", "chart", "looking at", "visual", ...]):
        return self.vision_agent.analyze_screen_context(command)
    ...
    elif "light" in cmd_lower or "plug" in cmd_lower or "iot" in cmd_lower:
        return self.tool_registry.execute_tool("toggle_smart_light", ...)

`"screen"` matched "take a screenshot", "screen recording", and every sentence
containing *on-screen*; `"light"` matched "flight", "delight", "highlight" and
"lightweight", so "i need to book a flight" reached the smart-home tool. Both
answered with total confidence about something they had not been asked.

`speak` and `history` are here for the opposite reason — they were correct, but
one of them was written twice (`cli.py` had its own copy of `history` and
`proactive`, so they worked in the terminal and answered "I'm not sure how to do
that yet" in the app). A skill is reachable from every surface by construction.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict

from core.contracts import AgentResult, SystemQuery
from core.desktop_paths import desktop_path
from core.skills import Skill, SkillRegistry


def register_system_skills(registry: SkillRegistry, planner: Any) -> None:
    """Registers the desktop, diagnostic and tool-registry skills."""

    # ── The screen ───────────────────────────────────────────────────────────
    def analyze_screen(_command: str = "", **_: Any) -> Dict[str, Any]:
        return planner.vision_agent.analyze_screen_context(_command)

    registry.register(Skill(
        name="analyze_screen",
        read_only=True,
        description="Read visible screen text locally or analyze it with an opted-in vision model",
        patterns=[
            "[(what is|whats|what's)] on my screen",
            "[(what is|whats|what's)] [(on|in)] [the] screen",
            "(read|describe|analyse|analyze|look at) my screen",
            "(read|describe|analyse|analyze) [the] screen",
            "what am i looking at",
            "[(what does|read)] the error on my screen [say]",
            "what is written on [my] screen",
        ],
        handler=analyze_screen,
        tier=1,
        offline=True,
    ))

    # ── Folders ──────────────────────────────────────────────────────────────
    # The old branch read the folder with `re.search(r'organize\\s+([^\\s,"]+)')`
    # and fell back to `"."` — the current working directory, which for the app
    # is the repository root. "organize my files" would have sorted the source
    # tree into Documents/Images/Other subfolders. A missing target is now a
    # question, not a default.
    def organize_folder(path: str = "", **_: Any) -> Dict[str, Any]:
        target = path.strip().strip("\"'")
        if not target:
            return AgentResult.failed(
                "Which folder should I organise? Give me a path, e.g. "
                "organize C:\\Users\\me\\Downloads",
                error="NO_FOLDER",
            ).as_dict()
        return planner.computer_agent.organize_directory(target)

    registry.register(Skill(
        name="organize_folder",
        requires_write_approval=True,
        description="Sort the files in a folder into subfolders by file type — it moves files, it does not delete them",
        patterns=[
            "(organize|organise|sort|tidy) {path}",
            "(organize|organise|sort|tidy) [the] (folder|directory|dir) {path}",
            "(organize|organise|sort|tidy) {path} by (type|file type|extension)",
        ],
        handler=organize_folder,
        tier=1,
        offline=True,
    ))

    def create_desktop_folder(name: str = "", **_: Any) -> Dict[str, Any]:
        clean_name = name.strip().strip("\"'")
        if not clean_name:
            return AgentResult.failed(
                "What should I name the desktop folder?", error="NO_FOLDER_NAME"
            ).as_dict()
        return planner.computer_agent.create_folder(clean_name)

    registry.register(Skill(
        name="create_desktop_folder",
        requires_write_approval=True,
        description="Create a folder on the desktop",
        patterns=[
            "(create|make|add) [a] [new] (folder|directory) on [my] desktop",
            "(create|make|add) [a] [new] desktop (folder|directory)",
            "(create|make|add) [a] [new] (folder|directory) called {name} on [my] desktop",
            "(create|make|add) [a] [new] (folder|directory) named {name} [on] [my] desktop",
            "(create|make|add) a (folder|directory) named {name}",
            "(create|make|add) a (folder|directory) called {name}",
        ],
        handler=create_desktop_folder,
        tier=1,
        offline=True,
        # The only skill that opts out of stage 3, and the reason is the
        # docstring above: it reaches `CoderAgent`, which writes Python and runs
        # it under `subprocess`. "A guess must not reach code execution"
        # (UPGRADE_PLAN §1.2) was the finding that removed the substring chain's
        # final `else`; a language model is a better guesser than that chain
        # was, but it is still guessing. Tier 1 is about reversibility, and this
        # exclusion is about what the implementation *does* — two different
        # questions, so it needs its own flag rather than a tier bump.
        llm_reachable=False,
    ))

    def rename_folder(source: str = "", name: str = "", **_: Any) -> Dict[str, Any]:
        if source.strip().lower() in {"", "that folder", "the folder", "this folder"}:
            return AgentResult.failed(
                "Which existing folder should I rename? Give me its path.",
                error="NO_SOURCE_FOLDER",
            ).as_dict()
        elif "\\" not in source and "/" not in source and ":" not in source:
            source = str(desktop_path() / source.strip())
        return planner.computer_agent.rename_folder(source, name)

    registry.register(Skill(
        name="rename_folder",
        requires_write_approval=True,
        description="Rename an existing folder",
        patterns=[
            "rename (that|the|this) folder to {name}",
            "rename {source} to {name}",
        ],
        handler=rename_folder,
        tier=1,
        offline=True,
    ))

    def delete_folder(target: str = "", **_: Any) -> Dict[str, Any]:
        path = target.strip().strip('"\'')
        if not path:
            return AgentResult.failed("Which folder should I delete?", error="NO_FOLDER").as_dict()
        if "\\" not in path and "/" not in path and ":" not in path:
            path = str(desktop_path() / path)
        return planner.require_tier2_approval(
            action_name="delete_folder",
            target=path,
            executor="delete_folder",
            executor_kwargs={"target": path},
            original_command=f"delete folder {path}",
            task_type="desktop_automation",
            agent="computer",
            detail_lines=["All files inside this folder will also be deleted."],
        )

    registry.register(Skill(
        name="delete_folder",
        description="Delete a folder and everything inside it (Tier 2 — asks first)",
        patterns=[
            "delete [the] folder {target}",
            "remove [the] folder {target}",
            "delete {target} folder",
        ],
        handler=delete_folder,
        tier=2,
        offline=True,
    ))

    # ── Processes ────────────────────────────────────────────────────────────
    def list_processes(**_: Any) -> Dict[str, Any]:
        return planner.computer_agent.list_running_processes()

    registry.register(Skill(
        name="list_processes",
        read_only=True,
        description="Programs running on this computer right now, as Task Manager shows them — not a to-do or shopping list",
        patterns=[
            "(list|show) [(the|my)] [running] (processes|programs|apps|tasks)",
            "[(what is|whats|what's)] running",
            "running (processes|programs|apps)",
            "task manager",
            # Word order again, the same lesson the volume patterns taught:
            # every pattern above puts the verb last, and "what processes are
            # running" — which is how people ask — matched none of them.
            "[(what|which)] (processes|programs|apps|tasks) are running",
            "[(what|which)] (processes|programs|apps|tasks) [(do i have)] running",
            "[(what is|whats|what's)] running [(right now|on my pc|on my computer)]",
            "[(show|tell)] me [(what|which)] (processes|programs|apps) are running",
        ],
        handler=list_processes,
        tier=1,
        offline=True,
    ))

    # ── Voice ────────────────────────────────────────────────────────────────
    # Anchored to the start of the command, and it always was — a bare `"say "`
    # substring also matches "what did I say about X", which belongs to memory.
    # The pattern makes the anchoring structural rather than a regex someone has
    # to remember to keep.
    def speak_text(phrase: str = "", **_: Any) -> Dict[str, Any]:
        text = phrase.strip().strip("\"'") or "M.O.N.D.A.Y. online."
        # Speech is performed once by MasterPlanner after the result is built.
        # Calling VoiceAgent here as well made CLI/API voice-enabled surfaces
        # synthesize the phrase twice.
        return AgentResult.ok(
            f'[Voice] M.O.N.D.A.Y. Speaking: "{text}"',
            evidence=SystemQuery(source="voice command", detail="queued once by planner"),
            data={"text": text, "speech": text, "intent": "speak_text"},
        ).as_dict()

    registry.register(Skill(
        name="speak_text",
        description="Read a given phrase aloud through the speakers — not a volume control",
        patterns=[
            "say it exactly {phrase}",
            "(say|speak) {phrase}",
            "say out loud {phrase}",
            "(read|say) {phrase} out loud",
        ],
        handler=speak_text,
        tier=1,
        offline=True,
    ))

    # ── The audit log ────────────────────────────────────────────────────────
    def audit_history(**_: Any) -> Dict[str, Any]:
        from core.security import get_action_history

        entries = get_action_history(limit=10)
        if not entries:
            return AgentResult.ok(
                "The action audit log is empty.",
                evidence=SystemQuery(source="local audit history", detail="0 entries"),
                data={"intent": "audit_log", "entries": [], "speech": "The audit log is empty."},
            ).as_dict()
        lines = [
            f"  {e.get('timestamp','')[:19].replace('T',' ')}  "
            f"T{e.get('tier','?')}  {e.get('action','')}  →  "
            f"{str(e.get('target',''))[:40]}  [{e.get('status','')}]"
            for e in entries
        ]
        return AgentResult.ok(
            "🔍 Recent actions (newest last):\n" + "\n".join(lines),
            evidence=SystemQuery(
                source="local audit history", detail=f"{len(entries)} entries"
            ),
            data={"intent": "audit_log", "entries": entries,
                  "speech": f"The last {len(entries)} actions are on screen."},
        ).as_dict()

    registry.register(Skill(
        name="audit_history",
        read_only=True,
        description="The action audit log",
        patterns=[
            "history", "log", "audit", "audit log", "action history",
            "(show|list) [(me|my)] [(recent|last)] (actions|history)",
            "what have you done",
        ],
        handler=audit_history,
        tier=1,
        offline=True,
    ))

    # ── Proactive suggestions (components 2.3 + 2.4) ─────────────────────────
    def proactive(**_: Any) -> Dict[str, Any]:
        sug_mem = planner.memory_agent.get_proactive_suggestions()
        sug_hab = planner.habit_agent.detect_habits_and_suggest()
        mem = [s.get("prompt") for s in sug_mem.get("suggestions", []) if s.get("prompt")]
        hab = [h.get("prompt") for h in sug_hab.get("suggestions", []) if h.get("prompt")]
        parts = ["🧠 Memory topics (Component 2.3 — clustering):"]
        parts += [f"  • {m}" for m in mem] or ["  (nothing yet — save a few memories first)"]
        parts.append("\n⚡ Workflow habits (Component 2.4 — association mining):")
        parts += [f"  • {h}" for h in hab] or ["  (no repeated patterns detected yet)"]
        return AgentResult.ok(
            "\n".join(parts),
            evidence=SystemQuery(
                source="components 2.3 + 2.4",
                detail=f"{len(mem)} memory topics, {len(hab)} habits",
            ),
            data={
                "intent": "proactive_suggestions",
                "memory_suggestions": mem,
                "habit_suggestions": hab,
                "speech": f"{len(mem)} memory topics and {len(hab)} habits.",
            },
        ).as_dict()

    registry.register(Skill(
        name="proactive_suggestions",
        read_only=True,
        description="Suggestions from the clustering and association models",
        patterns=[
            "proactive", "suggestions", "proactive suggestions",
            "what should i do next",
            "(show|give) me suggestions",
        ],
        handler=proactive,
        tier=1,
        offline=True,
    ))

    # ── Meetings ─────────────────────────────────────────────────────────────
    # Recording is available when sounddevice and a microphone are configured.
    # The agent reports missing capture support or device failures explicitly.
    def start_recording(_command: str = "", **_: Any) -> Dict[str, Any]:
        return planner.audio_summarizer_agent.start_meeting_recording(
            keep_audio="keep audio" in _command.casefold())

    registry.register(Skill(
        name="start_meeting_recording",
        requires_write_approval=True,
        llm_reachable=False,
        description="Record a meeting using the microphone with participant consent",
        patterns=[
            "(start|begin) (meeting|the meeting) recording [and keep audio]",
            "(start|begin) recording [(the|this)] meeting",
            "record (the|this) meeting",
            "record meeting",
        ],
        handler=start_recording,
        tier=1,
        offline=True,
    ))

    def stop_recording(_command: str = "", **_: Any) -> Dict[str, Any]:
        return planner.audio_summarizer_agent.stop_meeting_recording_and_summarize(
            discard="discard" in _command.casefold().split())

    registry.register(Skill(
        name="stop_meeting_recording",
        llm_reachable=False,
        description="Stop microphone recording and summarise its transcript",
        patterns=[
            "(stop|end|finish|discard) (meeting|the meeting) recording",
            "(stop|end|finish) recording [(the|this)] meeting",
            "(summarize|summarise) (the|this|my) meeting",
            "meeting notes",
        ],
        handler=stop_recording,
        tier=1,
        offline=True,
    ))

    # ── The inbox ────────────────────────────────────────────────────────────
    def read_latest_email(**_: Any) -> Dict[str, Any]:
        return planner.tool_registry.execute_tool("read_latest_email")

    registry.register(Skill(
        name="read_latest_email",
        read_only=True,
        description="Read the most recent inbox message (needs Gmail OAuth)",
        patterns=[
            "read [(my|the)] [(latest|last|newest)] email",
            "read [(my|the)] [(latest|last|newest)] (mail|inbox)",
            "check [(my|the)] (inbox|email|mail)",
            "[(do|have)] i (have|got) [any] [new] (email|emails|mail)",
            "any new (email|emails|mail)",
        ],
        handler=read_latest_email,
        tier=1,
        offline=False,
    ))

    # ── Data conversion ──────────────────────────────────────────────────────
    # The old branch defaulted a missing path to `"data/sample.csv"`, so a
    # command naming no file converted a different file and reported success.
    def convert_csv(path: str = "", **_: Any) -> Dict[str, Any]:
        target = path.strip().strip("\"'")
        if not target:
            return AgentResult.failed(
                "Which CSV should I convert? Give me the path.", error="NO_CSV"
            ).as_dict()
        return planner.tool_registry.execute_tool("convert_csv_to_json", csv_path=target)

    registry.register(Skill(
        name="convert_csv_to_json",
        requires_write_approval=True,
        description="Convert a CSV file to JSON",
        patterns=[
            "convert {path} to json",
            "convert [the] (csv|file) {path} to json",
            "turn {path} into json",
        ],
        handler=convert_csv,
        tier=1,
        offline=True,
    ))

    # ── Smart home ───────────────────────────────────────────────────────────
    # Home Assistant is opt-in and performs an external device change, so ask
    # before dispatch. Device domains and service names are allowlisted in the
    # client; arbitrary service calls cannot be formed from model output.
    def smart_home(device: str = "", _command: str = "", **_: Any) -> Dict[str, Any]:
        from core.intent_patterns import strip_civilities
        command = " ".join(strip_civilities(_command).casefold().split()).rstrip(".!?")
        action_match = re.search(r"^(?:(?:turn|switch) )?(on|off|open|close|stop|lock|unlock)\b| (on|off)$", command)
        action = (action_match[1] or action_match[2]) if action_match else ""
        kind_match = re.search(
            r"\b(light|lights|lamp|switch|plug|fan|media player|speaker|cover|blind|blinds|curtain|curtains|garage door|lock|door)(?: on| off)?$",
            command,
        )
        kind = kind_match[1] if kind_match else ""
        domain = {
            "light": "light", "lights": "light", "lamp": "light",
            "switch": "switch", "plug": "switch", "fan": "fan",
            "media player": "media_player", "speaker": "media_player",
            "cover": "cover", "blind": "cover", "blinds": "cover",
            "curtain": "cover", "curtains": "cover", "garage door": "cover",
            "lock": "lock", "door": "lock",
        }.get(kind)
        if not domain:
            return AgentResult.failed("That Home Assistant device type is not supported.", error="UNSUPPORTED_DEVICE").as_dict()
        if action in {"on", "off"}:
            service = "turn_" + action
        elif domain == "cover":
            service = action + "_cover"
        else:
            service = action
        return planner.tool_registry.execute_tool(
            "control_home_assistant",
            domain=domain,
            device_name=device.strip(),
            service=service,
        )

    def smart_light(device: str = "", _command: str = "", **_: Any) -> Dict[str, Any]:
        # A model may propose this legacy skill, but it cannot supply the action
        # or substitute its own device name. Re-parse the original user request.
        from core.intent_patterns import strip_civilities

        command = " ".join(strip_civilities(_command).casefold().split()).rstrip(".!?")
        request = registry.match_pattern(command)
        if not request or request.intent != "toggle_smart_light":
            return AgentResult.failed("Name the device and say turn on or turn off.", error="NEEDS_INPUT").as_dict()
        captured = request.slots.get("device", "").strip()
        if captured in {"", "the", "my", "all"} or captured.casefold() != device.strip().casefold():
            return AgentResult.failed("Please name one light or switch.", error="NEEDS_INPUT").as_dict()
        return smart_home(captured, command)

    registry.register(Skill(
        name="toggle_smart_light",
        description="Switch a named Home Assistant light, plug or switch on or off",
        required=("device",),
        requires_write_approval=True,
        patterns=[
            "(turn|switch) (on|off) [(the|my)] {device} (light|lights|lamp|switch|plug)",
            "(turn|switch|toggle) [(the|my)] {device} (light|lights|lamp|switch|plug) (on|off)",
        ],
        handler=smart_light, tier=1, offline=True,
    ))

    registry.register(Skill(
        name="control_home_assistant_device",
        llm_reachable=False,
        required=("device",),
        requires_write_approval=True,
        description="Control an allowlisted Home Assistant device after confirmation",
        patterns=[
            "(turn|switch) (on|off) [(the|my)] {device} (fan|media player|speaker)",
            "turn [(the|my)] {device} (fan|media player|speaker) (on|off)",
            "(switch|toggle) [(the|my)] {device} (fan|media player|speaker) (on|off)",
            "(open|close|stop) [(the|my)] {device} (cover|blind|blinds|curtain|curtains|garage door)",
            "(lock|unlock) [(the|my)] {device} (lock|door)",
        ],
        handler=smart_home,
        tier=1,
        offline=True,
    ))

    # ── Calendar and notifications ───────────────────────────────────────────
    # `/help` advertises both of these. Neither was reachable: no branch in the
    # chain mentioned `schedule` or `notify`, so both fell through to the coder
    # agent and were answered "I'm not sure how to do that yet" — a help menu
    # promising something the router had no way to deliver.
    def schedule_event(title: str = "", when: str = "", **_: Any) -> Dict[str, Any]:
        name = title.strip().strip("\"'")
        moment = when.strip().strip("\"'")
        if not name:
            return AgentResult.failed(
                "What should I put in the calendar?", error="NO_EVENT_TITLE"
            ).as_dict()
        if not moment:
            # Recording an event with no time is worse than declining: it looks
            # scheduled and will never come up.
            return AgentResult.failed(
                f"When is '{name}'? Try: schedule {name} at tomorrow 3pm",
                error="NO_EVENT_TIME",
            ).as_dict()
        return planner.comms_agent.schedule_calendar_event(name, moment)

    registry.register(Skill(
        name="schedule_event",
        requires_write_approval=True,
        description="Add a new event, meeting or reminder to the local calendar at a given time",
        patterns=[
            "(schedule|add|create|book) [(a|an)] [(meeting|event|appointment)] {title} (at|on|for) {when}",
            "(schedule|add|create|book) {title} (at|on|for) {when}",
            "put {title} in [my] calendar (at|on|for) {when}",
            "remind me about {title} (at|on) {when}",
        ],
        handler=schedule_event,
        tier=1,
        offline=True,
    ))

    def upcoming_events(**_: Any) -> Dict[str, Any]:
        return planner.comms_agent.get_upcoming_events()

    registry.register(Skill(
        name="upcoming_events",
        read_only=True,
        description="Read what is coming up in the saved calendar — meetings, events and reminders already added",
        patterns=[
            "[(what is|whats|what's)] [(on|in)] my calendar",
            "[(what are|show|list)] [my] [(upcoming|next)] (events|meetings|appointments)",
            "calendar",
            "[(do|have)] i have (anything|any meetings) [(today|tomorrow|coming up)]",
        ],
        handler=upcoming_events,
        tier=1,
        offline=True,
    ))

    def notify(text: str = "", **_: Any) -> Dict[str, Any]:
        body = text.strip().strip("\"'")
        if not body:
            return AgentResult.failed(
                "What should the notification say?", error="NO_NOTIFICATION_TEXT"
            ).as_dict()
        return planner.comms_agent.send_desktop_notification("M.O.N.D.A.Y.", body)

    registry.register(Skill(
        name="desktop_notification",
        description="Pop a desktop notification on screen now — not a scheduled reminder",
        patterns=[
            "notify me {text}",
            "(show|send|pop) [me] [a] notification {text}",
            "(show|send|pop) [me] [a] notification saying {text}",
        ],
        handler=notify,
        tier=1,
        offline=True,
    ))
