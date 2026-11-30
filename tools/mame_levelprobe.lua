-- MAME autoboot probe for level placement tests (used by tools/leveltest.sh).
--
-- Takes a snapshot at each LevelStep in PROBE_STEPS and logs, as one JSON
-- line per snapshot, the object table that snapshot shows.
--
-- Frame sync: the game draws with SHR shadowing inhibited ($E1C035 & $1C),
-- so the display always shows the PREVIOUS game frame. While inhibited
-- during step k we record the state; the snapshot of state k is taken while
-- inhibited during step k+1, when the display shows exactly what was drawn
-- from state k.
--
-- Env: PROBE_SYMS  "Name=HEX,..." segment offsets (tools/syms.py)
--      PROBE_STEPS "4,8,12"       LevelStep values to capture
--      PROBE_LOG   path of the JSON-lines log to write
--      PROBE_TIMEOUT emulated seconds before giving up (default 400)

local syms = {}
for k, v in string.gmatch(os.getenv("PROBE_SYMS") or "", "([%w_]+)=(%x+)") do
  syms[k] = tonumber(v, 16)
end
local steps, want = {}, {}
for s in string.gmatch(os.getenv("PROBE_STEPS") or "", "%d+") do
  steps[#steps + 1] = tonumber(s); want[tonumber(s)] = true
end
local timeout = tonumber(os.getenv("PROBE_TIMEOUT") or "400")
local log = assert(io.open(os.getenv("PROBE_LOG"), "w"))

local sig = { 56, 44, 34, 28, 22, 18, 15, 12, 10, 8, 6, 5, 4, 3, 2, 1 }
local sp, base
local nextSearch = 30
local saved, shot, nshot = {}, {}, 0

-- Scan expansion RAM only (banks $02-$7F). Never read banks $00/$01/$E0/$E1:
-- reads of $C0xx there hit I/O soft switches and derail the machine.
local function find()
  for bank = 0x02, 0x7f do
    for off = 0, 0xfff0 do
      local a = bank * 0x10000 + off
      if sp:read_u8(a) == 56 and sp:read_u8(a + 1) == 44 then
        local ok = true
        for i = 3, 16 do
          if sp:read_u8(a + i - 1) ~= sig[i] then ok = false; break end
        end
        if ok then return a end
      end
    end
  end
end

local function w(name, o) return sp:read_u16(base + syms[name] + (o or 0)) end

local function state()
  local objs = {}
  for slot = 0, 23 do
    local o = slot * 8
    local depth = w("ObjArray", o + 2)
    if depth ~= 0xFFFF then
      objs[#objs + 1] = string.format(
        '{"slot":%d,"nature":%d,"depth":%d,"hori":%d,"alt":%d,"z":%d}',
        slot, w("ObjArray", o + 4) & 0xFF, depth, w("ObjArray", o),
        w("ObjArray", o + 6), w("ObjZ", o))
    end
  end
  return {
    step = w("LevelStep"),
    json = string.format(
      '"step":%d,"cx":%d,"ligne":%d,"hrow":%d,"hcol":%d,"objs":[%s]',
      w("LevelStep"), w("Coordonnee_X"), w("Ligne_Damier"),
      w("HarrierRow"), w("HarrierCol"), table.concat(objs, ","))
  }
end

local function finish(msg)
  if msg then print(msg) end
  log:close()
  manager.machine:exit()
end

sub = emu.add_machine_frame_notifier(function()
  local now = manager.machine.time.seconds
  if now > timeout then
    manager.machine.video:snapshot()   -- show what was on screen
    return finish(string.format("PROBE TIMEOUT at %.0fs: base=%s, %d/%d snapshots, last step=%s",
      now, base and string.format("$%06X", base) or "not found", nshot, #steps,
      base and tostring(w("LevelStep")) or "?"))
  end
  sp = sp or manager.machine.devices[":maincpu"].spaces["program"]
  if not base then
    if now < nextSearch then return end
    local a = find()
    if not a then nextSearch = now + 2; return end
    base = a - syms.Decalage_Y
    local h = {}
    for i = 0, 255 do h[#h + 1] = sp:read_u8(base + syms.Shape_Hauteur + i) end
    log:write('{"type":"meta","shape_hauteur":[' .. table.concat(h, ",") .. "]}\n")
    print(string.format("PROBE segment base $%06X", base))
  end
  if (sp:read_u8(0xE1C035) & 0x1C) == 0 then return end   -- not drawing
  local st = state()
  local k = st.step
  saved[k] = st
  local prev = k - 1
  if want[prev] and saved[prev] and not shot[prev] then
    manager.machine.video:snapshot()
    shot[prev] = true
    log:write(string.format('{"type":"shot","index":%d,%s}\n', nshot, saved[prev].json))
    log:flush()
    print(string.format("PROBE snapshot %d = step %d", nshot, prev))
    nshot = nshot + 1
    if nshot == #steps then return finish() end
  end
end)
