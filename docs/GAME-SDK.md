# Game SDK contract v0 — proposal

The SDK is a small, engine-agnostic TypeScript/JavaScript adapter for self-contained web games. Start from a Pillowfort ZIP, original hand-written browser game, Canvas/Phaser/PixiJS/Three.js, or any equivalent that passes validation. The SDK must also run in a local development harness; no special Pi needed for basic game authoring.

## Distribution contract
- Source folder in arcade-games/games/<stable-id>/ with provenance/license, original art/assets, build instructions, lockfile if dependencies, and draft manifest. Build emits a self-contained directory containing manifest.json, entry point (index.html by convention) and referenced assets. Packages contain no source credentials or external dependencies at runtime.
- Release package ZIP contains the built directory content at its root, not dev sources or tool caches. Use normalized relative paths, limits on size/count and verified package metadata; no executable native code. Archive contents strictly validated. Refer to manifest draft in arcade-games; schema is provisional until first export.
- Catalog release entry records immutable artifact URL, sha256 and size, manifest ID/version and compatibility metadata. Catalog is independently authenticated and points only to approved entries. Games version independently of OS; SDK and package schema version separately. Keep stable IDs permanently.

## Proposed host interface
Names/signatures are illustrative and will be finalized after integration proof of concept:
```ts
type Action = "up"|"down"|"left"|"right"|"confirm"|"back"|"primary"|"secondary"|"pause";
interface ArcadeHost {
  input: { isDown(action: Action, player?: number): boolean; pressed(action: Action, player?: number): boolean; axis(name: "moveX"|"moveY", player?: number): number };
  saves: { get<T>(key: string): Promise<T | null>; set<T>(key: string, value: T): Promise<void> };
  audio: { getVolume(): number; isMuted(): boolean };
  lifecycle: { onPause(handler: () => void): () => void; onResume(handler: () => void): () => void; requestExit(): void };
}
```
- Input maps hardware to logical actions with per-device remapping, keyboard fallback, edge/gamepad polling, dead zones, player slot assignment and disconnect handling. System home chord intercepted outside the web game. Respect pause/resume (timers, input, sound); keep native exit usable even if game doesn't respond.
- Saves: async broker validates key/value size, title namespace and schema/version; atomic write before ack; migration must be rollback safe. Never pass arbitrary file paths. Game-specific high-score conventions TBD. Separate per-player data only when profiles are added. Saves preserved on update/uninstall by default.
- Audio: game respects global gain/mute and pause. Display: responsive at 720p/1080p, safe margins, full screen, accessible text, no browser controls. State persists across independent launch. Local multiplayer optional.
- Browser sandbox: no remote fetch, arbitrary OS APIs or direct access to privileged endpoints. Only narrow vetted broker messages and built-in game APIs. Host validates all incoming messages and origin/identity; test malicious and malformed requests.

## Developer experience
Publish template and eventual CLI: create, dev (local harness), validate (manifest/assets/no external runtime fetch), test (keyboard/controller + offline), package (deterministic ZIP), publish (maintainer-approved CI only). Test representative real Pillowfort export against plain static assets before choosing build adaptors. Include an original simple arcade sample and clear AGENTS.md prompt contract.

## Acceptance
Input can be tested in desktop harness, on target Pi controller, and using keyboard; two player slots tested independently. No network required for start or gameplay. Game can pause/resume and be killed by system, returns to launcher without losing committed save. Malicious title cannot read another's saved data or invoke host privileges. Validate old/new runtime compatibility and fail gracefully with useful message.
