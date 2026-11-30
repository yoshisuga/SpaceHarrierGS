-- MAME autoboot script: take a snapshot at each emulated time listed in
-- SNAP_TIMES (comma-separated seconds), then exit. Used by tools/mame_snap.sh.
local times = {}
for t in string.gmatch(os.getenv("SNAP_TIMES") or "70,72,74", "[^,]+") do
  times[#times + 1] = tonumber(t)
end
local idx = 1
snap_sub = emu.add_machine_frame_notifier(function()
  local now = manager.machine.time.seconds
  if idx <= #times and now >= times[idx] then
    manager.machine.video:snapshot()
    print(string.format("snapshot @ %.1fs", now))
    idx = idx + 1
    if idx > #times then manager.machine:exit() end
  end
end)
