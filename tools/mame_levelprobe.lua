-- MAME autoboot probe for level placement tests (used by tools/leveltest.sh).
--
-- Takes a snapshot at each LevelStep in PROBE_STEPS and logs, as one JSON
-- line per snapshot, the object table that snapshot shows.
--
-- Frame sync: the game draws with SHR shadowing inhibited ($E1C035 & $1C),
-- so the display always shows the PREVIOUS game frame. A write tap on
-- AnimClock (incremented once per frame, after drawing, before WaitVBL and
-- the copy) runs onFrame for every game frame: it records that frame's
-- state, and a snapshot taken then shows exactly the frame before it.
--
-- Env: PROBE_SYMS  "Name=HEX,..." segment offsets (tools/syms.py)
--      PROBE_STEPS "4,8,12"       LevelStep values to capture
--      PROBE_LOG   path of the JSON-lines log to write
--      PROBE_TIMEOUT emulated seconds before giving up (default 400)
--      PROBE_HARRIER "step:col:row;..." (optional) put the Harrier at col/row
--                    once LevelStep reaches step (the test can't move the
--                    mouse; with no mouse input the position sticks)
--
--      PROBE_FIRE "7,32,..."  (optional) press fire once LevelStep reaches
--                    each step (sets FireFlag, as the spacebar does)
--      PROBE_INVINCIBLE=1 (optional) keep the Harrier invincible
--      PROBE_TRACE=1 (optional) log {"type":"frame"} for every game frame
--      PROBE_FRAMES=N (optional) stop after N game frames (else after the
--                    last requested step)
--
-- Snapshots: a requested step is captured on the first displayed frame at
-- or past it (steps advance by speed/16 per frame).
--
-- Logs {"type":"explode"} when a scenery slot turns into an explosion
-- (it was shot), and {"type":"fire"} for each fire press.
-- Also logs {"type":"hit"} with the object table whenever PlayerDead goes
-- 0 -> non-zero, and snapshots the frame in which the hit happened.

local syms = {}
for k, v in string.gmatch(os.getenv("PROBE_SYMS") or "", "([%w_]+)=(%x+)") do
  syms[k] = tonumber(v, 16)
end
local steps, want = {}, {}
for s in string.gmatch(os.getenv("PROBE_STEPS") or "", "%d+") do
  steps[#steps + 1] = tonumber(s); want[tonumber(s)] = true
end
local timeout = tonumber(os.getenv("PROBE_TIMEOUT") or "400")
local moves = {}
for st, c, r in string.gmatch(os.getenv("PROBE_HARRIER") or "", "(%d+):(%d+):(%d+)") do
  moves[#moves + 1] = { step = tonumber(st), col = tonumber(c), row = tonumber(r) }
end
local fires = {}
for st in string.gmatch(os.getenv("PROBE_FIRE") or "", "%d+") do
  fires[#fires + 1] = { step = tonumber(st) }
end
local invincible = os.getenv("PROBE_INVINCIBLE") == "1"
local prevNat = {}
local nfile = 0          -- MAME numbers snapshots 0000, 0001, ... in order
local wasDead, hitPending, wasDrawing = false, nil, false
local log = assert(io.open(os.getenv("PROBE_LOG"), "w"))

local sig = { 56, 44, 34, 28, 22, 18, 15, 12, 10, 8, 6, 5, 4, 3, 2, 1 }
local sp, base
local nextSearch = 30
local shot, nshot = {}, 0
local prevDrawn, nframes = nil, 0
local frameTap, onFrame = nil, nil
local started = false             -- a frame past step 0 seen (loops go back to 0)
local trace = os.getenv("PROBE_TRACE") == "1"
local maxFrames = tonumber(os.getenv("PROBE_FRAMES") or "")

-- Scan expansion RAM only (banks $02-$7F). Never read banks $00/$01/$E0/$E1:
-- reads of $C0xx there hit I/O soft switches and derail the machine.
local function find()
  -- banks $00-$7F and $E0/$E1 (the loader can place the segment in any
  -- of them), skipping the I/O page $C000-$CFFF of banks $00/$01/$E0/$E1
  local banks = { 0xe0, 0xe1 }
  for b = 0x00, 0x7f do banks[#banks + 1] = b end
  for _, bank in ipairs(banks) do
    local special = bank < 2 or bank >= 0xe0
    for off = 0, 0xfff0 do
      if special and off >= 0xc000 and off < 0xd000 then goto continue end
      local a = bank * 0x10000 + off
      if sp:read_u8(a) == 56 and sp:read_u8(a + 1) == 44 then
        local ok = true
        for i = 3, 16 do
          if sp:read_u8(a + i - 1) ~= sig[i] then ok = false; break end
        end
        -- the live segment: SegSelf holds its own (relocated) address, which
        -- stale copies of the file (loader buffers) don't
        local self = a - syms.Decalage_Y + syms.SegSelf
        if ok and (sp:read_u32(self) & 0xFFFFFF) == self then return a end
      end
      ::continue::
    end
  end
end

local function w(name, o) return sp:read_u16(base + syms[name] + (o or 0)) end

-- Optional level-system fields (when the symbols were passed in)
local function extra()
  local t = {}
  for _, n in ipairs({ "ScrollSpeed", "CurrentStage", "LevelFrac", "LevelEvt",
                       "LevelEvtOn", "AmbDensity", "BossHealth", "BossActive",
                       "FontOk", "CurSong" }) do
    if syms[n] then t[#t + 1] = string.format('"%s":%d', n, w(n)) end
  end
  -- Palette 0 checker colours ($4 and $E): bank $E1 RAM, not I/O
  t[#t + 1] = string.format('"pal0":[%d,%d]', sp:read_u16(0xE19E08), sp:read_u16(0xE19E1C))
  -- Whole palettes 0 (ground) and 10 (sky band), for boss palettes
  local function pal(n)
    local c = {}
    for i = 0, 15 do c[#c + 1] = tostring(sp:read_u16(0xE19E00 + n * 32 + i * 2)) end
    return "[" .. table.concat(c, ",") .. "]"
  end
  t[#t + 1] = '"palette0":' .. pal(0) .. ',"palette10":' .. pal(10)
  return table.concat(t, ",") .. ","
end

local function state()
  local objs = {}
  for slot = 0, 27 do   -- MAX_OBJECTS = 28
    local o = slot * 8
    local depth = w("ObjArray", o + 2)
    if depth ~= 0xFFFF then
      -- wave enemies: EnOpen (path says "open": animation at any depth)
      local open = 0
      if syms.EnOpen and slot >= 8 and slot < 16 then open = w("EnOpen", (slot - 8) * 2) end
      objs[#objs + 1] = string.format(
        '{"slot":%d,"nature":%d,"depth":%d,"hori":%d,"alt":%d,"z":%d,"open":%d}',
        slot, w("ObjArray", o + 4) & 0xFF, depth, w("ObjArray", o),
        w("ObjArray", o + 6), w("ObjZ", o), open)
    end
  end
  return {
    dead = w("PlayerDead") ~= 0,
    step = w("LevelStep"),
    json = string.format(
      '"step":%d,"dead":%d,"cx":%d,"ligne":%d,"hrow":%d,"hcol":%d,%s"objs":[%s]',
      w("LevelStep"), w("PlayerDead"), w("Coordonnee_X"), w("Ligne_Damier"),
      w("HarrierRow"), w("HarrierCol"), extra(), table.concat(objs, ","))
  }
end

local function finish(msg)
  if msg then print(msg) end
  log:close()
  manager.machine:exit()
end

-- One game frame, called from the AnimClock tap: the game has just drawn
-- frame st (shadowing still inhibited, so the display memory holds exactly
-- the frame before it, prevDrawn, until this one is copied after WaitVBL).
-- Snapshots taken here show prevDrawn. (Sampling the shadow register once
-- per video frame misses frames that take a single VBL, and a snapshot
-- taken at the video frame's end can catch the next frame's copy.)
onFrame = function(st)
  local starting = true
  local k = st.step
  -- PROBE_RAW=N: print raw scenery slots (0-7) + Z for each frame up to step N
  if os.getenv("PROBE_RAW") and k <= tonumber(os.getenv("PROBE_RAW")) and k ~= lastRaw then
    lastRaw = k
    local r = {}
    for slot = 0, 7 do
      local o = slot * 8
      r[#r + 1] = string.format("%d:[%04X %04X %04X %04X z%04X]", slot,
        w("ObjArray", o), w("ObjArray", o + 2), w("ObjArray", o + 4), w("ObjArray", o + 6), w("ObjZ", o))
    end
    print(string.format("PROBE raw step %d: %s", k, table.concat(r, " ")))
  end

  -- Once the level runs: the enemy sprite set it loaded (ShapeInfo and
  -- ObjFlags for every type, shape widths and heights, each enemy slot's
  -- compiled code end) for the checkers
  if not eslotsLogged and k >= 1 then
    eslotsLogged = true
    local si, of, lg, ht, en = {}, {}, {}, {}, {}
    for i = 0, 13 * 3 + 2 do si[#si + 1] = sp:read_u16(base + syms.ShapeInfo + i * 2) end
    for i = 0, 13 do of[#of + 1] = sp:read_u16(base + syms.ObjFlags + i * 2) end
    for i = 0, 447 do
      lg[#lg + 1] = sp:read_u8(base + syms.Shape_Largeur + i)
      ht[#ht + 1] = sp:read_u8(base + syms.Shape_Hauteur + i)
    end
    for i = 0, 7 do en[#en + 1] = sp:read_u16(base + syms.EslotEnd + i * 2) end
    log:write('{"type":"eslots","shapeinfo":[' .. table.concat(si, ",") .. '],"objflags":['
      .. table.concat(of, ",") .. '],"largeur":[' .. table.concat(lg, ",") .. '],"hauteur":['
      .. table.concat(ht, ",") .. '],"code_end":[' .. table.concat(en, ",") .. ']}\n')
  end

  -- Scripted Harrier position: hold the latest entry whose step has been
  -- reached, every frame (the game's mouse reads would otherwise move it)
  local cur
  for _, m in ipairs(moves) do
    if k >= m.step then cur = m end
  end
  if cur and not st.dead then
    sp:write_u16(base + syms.HarrierCol, cur.col)
    sp:write_u16(base + syms.HarrierRow, cur.row)
    if not cur.done then
      cur.done = true
      print(string.format("PROBE harrier -> col %d row %d at step %d", cur.col, cur.row, k))
    end
  end

  if invincible then sp:write_u16(base + syms.Invincible, 1) end
  for _, f in ipairs(fires) do
    if not f.done and k >= f.step then
      sp:write_u16(base + syms.FireFlag, 1)
      f.done = true
      log:write(string.format('{"type":"fire","step":%d,"hcol":%d,"hrow":%d}\n',
        k, w("HarrierCol"), w("HarrierRow")))
      print(string.format("PROBE fire at step %d", k))
    end
  end
  -- Scenery slot became an explosion (EXPLO_NATURE $82): it was shot
  for slot = 0, 7 do
    local o = slot * 8
    local nat = w("ObjArray", o + 4) & 0xFF
    local active = w("ObjArray", o + 2) ~= 0xFFFF
    if active and nat == 0x82 and prevNat[slot] and prevNat[slot] ~= 0x82 then
      log:write(string.format('{"type":"explode","step":%d,"slot":%d,"was":%d,"hori":%d,"cx":%d,"depth":%d}\n',
        k, slot, prevNat[slot], w("ObjArray", o), w("Coordonnee_X"), w("ObjArray", o + 2)))
      print(string.format("PROBE slot %d (nature %d) exploded at step %d", slot, prevNat[slot], k))
    end
    prevNat[slot] = active and nat or nil
  end

  -- Player hit: log the state of the frame it happened in; snapshot it once
  -- the next frame starts drawing (the display then shows the hit frame).
  if hitPending and starting then
    manager.machine.video:snapshot()
    log:write(string.format('{"type":"hitshot","index":%d,"step":%d}\n', nfile, hitPending))
    nfile = nfile + 1
    hitPending = nil
  end
  if st.dead and not wasDead then
    log:write(string.format('{"type":"hit",%s}\n', st.json))
    log:flush()
    print(string.format("PROBE player hit at step %d", k))
    hitPending = k
  end
  wasDead = st.dead

  -- A new game frame started drawing: the display now shows prevDrawn,
  -- the state the previous frame was drawn from.
  if starting and prevDrawn then
    if prevDrawn.step > 0 then started = true end
    if started then                            -- (not frames before the level starts)
      nframes = nframes + 1
      if trace then
        log:write(string.format('{"type":"frame","n":%d,%s}\n', nframes, prevDrawn.json))
      end
    end
    -- Screenshot every requested step this frame has reached (steps can
    -- advance by more than 1 per frame at higher speeds)
    local reached = {}
    for _, s in ipairs(steps) do
      if not shot[s] and prevDrawn.step >= s then reached[#reached + 1] = s end
    end
    if #reached > 0 then
      for _, s in ipairs(reached) do shot[s] = true end
      nshot = nshot + #reached
      if prevDrawn.dead then
        log:write(string.format('{"type":"skipped","step":%d,"reason":"player dead"}\n', prevDrawn.step))
        print(string.format("PROBE step %d skipped (player dead)", prevDrawn.step))
      else
        manager.machine.video:snapshot()
        log:write(string.format('{"type":"shot","index":%d,%s}\n', nfile, prevDrawn.json))
        print(string.format("PROBE snapshot %d = step %d", nfile, prevDrawn.step))
        nfile = nfile + 1
      end
      log:flush()
    end
    local stepsDone = nshot == #steps
    local framesDone = maxFrames and nframes >= maxFrames
    if (stepsDone and not maxFrames or framesDone) and not hitPending then
      log:write(string.format('{"type":"done","step":%d,"frames":%d}\n', k, nframes))
      return finish()
    end
  end
  prevDrawn = st
end

sub = emu.add_machine_frame_notifier(function()
  local now = manager.machine.time.seconds
  if now > timeout then
    manager.machine.video:snapshot()   -- show what was on screen
    -- Crash diagnostics (all plain RAM: no I/O reads)
    local cpu = manager.machine.devices[":maincpu"]
    local s = cpu.state["S"] and cpu.state["S"].value or 0
    local t = {}
    for i = 1, 24 do t[#t + 1] = string.format("%02X", sp:read_u8((s + i) & 0xFFFF)) end
    print(string.format("PROBE CPU PC=%06X S=%04X stack: %s",
      cpu.state["PC"] and cpu.state["PC"].value or 0, s, table.concat(t, " ")))
    for sh = 24, 100, 1 do
      local a = 0x44F100 + sh * 4
      if sp:read_u8(a) ~= 0x5C or sp:read_u8(a + 3) < 0x49 or sp:read_u8(a + 3) > 0x50 then
        print(string.format("PROBE TABLE_ROUT[%d] at %06X looks bad: %02X %02X %02X %02X",
          sh, a, sp:read_u8(a), sp:read_u8(a + 1), sp:read_u8(a + 2), sp:read_u8(a + 3)))
      end
    end
    -- PROBE_ROUT="lo-hi": print where those TABLE_ROUT entries jump
    local rl, rh = string.match(os.getenv("PROBE_ROUT") or "", "(%d+)-(%d+)")
    if rl then
      local t = {}
      for sh = tonumber(rl), tonumber(rh) do
        local a = 0x44F100 + sh * 4
        t[#t + 1] = string.format("%d:%02X%02X%02X", sh, sp:read_u8(a + 3),
          sp:read_u8(a + 2), sp:read_u8(a + 1))
      end
      print("PROBE ROUT " .. table.concat(t, " "))
    end
    -- Print_Shape working variables at the moment it stopped
    if base then
      local names = { "_Nbr_Shape", "_Colonne_Shape", "_screenRow", "_Exploreur",
                      "_Profondeur", "_siFlags", "_plTmp" }
      local v = {}
      for _, n in ipairs(names) do
        if syms[n] then v[#v + 1] = string.format("%s=%04X", n, w(n)) end
      end
      if syms._dsJSL then
        v[#v + 1] = string.format("JSL target=%02X%02X%02X", sp:read_u8(base + syms._dsJSL + 3),
          sp:read_u8(base + syms._dsJSL + 2), sp:read_u8(base + syms._dsJSL + 1))
      end
      print("PROBE vars " .. table.concat(v, " "))
    end
    -- Old program stack (S was $17F8 at the BRK): bank 0 RAM, safe to read
    local st = {}
    for i = 0x17F9, 0x1818 do st[#st + 1] = string.format("%02X", sp:read_u8(i)) end
    print("PROBE stack $17F9: " .. table.concat(st, " "))
    if base and syms.Shape_Largeur then
      local wl = {}
      for sh = 24, 100 do wl[#wl + 1] = sp:read_u8(base + syms.Shape_Largeur + sh) end
      print("PROBE Shape_Largeur[24..100]: " .. table.concat(wl, ","))
    end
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
    for i = 0, 447 do h[#h + 1] = sp:read_u8(base + syms.Shape_Hauteur + i) end
    log:write('{"type":"meta","shape_hauteur":[' .. table.concat(h, ",") .. "]}\n")
    print(string.format("PROBE segment base $%06X", base))
    -- Game frames: the game increments AnimClock once per frame, after
    -- drawing it and before WaitVBL and the copy to the display, so the
    -- state then is the state the frame was drawn from. (A light frame
    -- takes a single VBL: sampling the shadow register once per video
    -- frame can miss every frame, and taps on that I/O register are not
    -- reliable.)
    local ac = base + syms.AnimClock
    frameTap = sp:install_write_tap(ac, ac, "probeframe", function()
      onFrame(state())
    end)
    -- PROBE_WATCHABS="lo-hi" (absolute hex addresses): log the PC of every
    -- write there once the level is running (LevelStep > 0)
    local al, ah = string.match(os.getenv("PROBE_WATCHABS") or "", "(%x+)-(%x+)")
    if al then
      local cpu = manager.machine.devices[":maincpu"]
      local seen = {}
      watchAbs = sp:install_write_tap(tonumber(al, 16), tonumber(ah, 16), "probewatchabs",
        function(offset, data, mask)
          if sp:read_u16(base + syms.LevelStep) == 0 then return end
          local pc = cpu.state["PC"].value
          local key = string.format("%06X", pc)
          if not seen[key] then
            seen[key] = true
            print(string.format("PROBE abs write @%06X data=%04X by PC=%06X (seg+%04X) step=%d",
              offset, data, pc, (pc - base) & 0xFFFF, sp:read_u16(base + syms.LevelStep)))
          end
        end)
    end
    -- PROBE_WATCH="lo-hi" (offsets from ObjArray, hex): log the PC of every
    -- write into that range (debug aid for memory corruption)
    local wl, wh = string.match(os.getenv("PROBE_WATCH") or "", "(%x+)-(%x+)")
    if wl then
      local a0 = base + syms.ObjArray + tonumber(wl, 16)
      local a1 = base + syms.ObjArray + tonumber(wh, 16)
      local cpu = manager.machine.devices[":maincpu"]
      local seen = {}
      watchTap = sp:install_write_tap(a0, a1, "probewatch", function(offset, data, mask)
        local pc = cpu.state["PC"].value
        local key = string.format("%06X", pc)
        if not seen[key] then
          seen[key] = true
          print(string.format("PROBE write @%06X (ObjArray+%X) data=%04X by PC=%06X (seg+%04X) step=%d",
            offset, offset - base - syms.ObjArray, data, pc, (pc - base) & 0xFFFF, w("LevelStep")))
        end
      end)
    end
  end
  -- (each game frame is handled by onFrame, from the AnimClock tap)
end)
