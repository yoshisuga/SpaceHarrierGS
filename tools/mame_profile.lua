-- MAME autoboot profiler (used by tools/profile.sh).
--
-- Once the game is running, installs read and write taps on the memory the
-- game uses and counts every access against the CPU's program counter at
-- that moment (bucketed by 16 bytes). Memory accesses approximate cycles
-- on the 65816. Writes a histogram to PROFILE_OUT and exits.
--
-- Env: PROFILE_SYMS  "Decalage_Y=HEX,LevelStep=HEX" (tools/syms.py)
--      PROFILE_SECS  emulated seconds to profile (default 4)
--      PROFILE_OUT   output path
--      PROFILE_FROM  LevelStep to start at (default 20)
--      PROFILE_CAP=1 keep the game's frame cap (default: lifted, raw speed)

local syms = {}
for k, v in string.gmatch(os.getenv("PROFILE_SYMS") or "", "([%w_]+)=(%x+)") do
  syms[k] = tonumber(v, 16)
end
local secs = tonumber(os.getenv("PROFILE_SECS") or "4")
local from = tonumber(os.getenv("PROFILE_FROM") or "20")
local sig = { 56, 44, 34, 28, 22, 18, 15, 12, 10, 8, 6, 5, 4, 3, 2, 1 }
local sp, base, cpu, t0, step0
local hist, total = {}, 0
local taps = {}
local frames = 0     -- game frames: writes to _fpsFrames' low byte (UpdateFps incs it each frame)
local nextSearch = 30

local function find()   -- expansion RAM only (never touch I/O)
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

local function count()
  local pc = cpu.state["PC"].value & 0xFFFFFF   -- exact PC (16-byte buckets misattributed WaitVBL)
  hist[pc] = (hist[pc] or 0) + 1
  total = total + 1
end

local function install()
  -- bank 0/1: direct page, stack, shadow screen; game code segment bank;
  -- $40-$50: compiled routines, shape data, checkerboard image, level
  local codeBank = base & 0xFF0000
  local ranges = { { 0x000000, 0x01FFFF }, { codeBank, codeBank + 0xFFFF },
                   { 0x400000, 0x50FFFF } }
  for i, r in ipairs(ranges) do
    taps[#taps + 1] = sp:install_read_tap(r[1], r[2], "prof_r" .. i, function() count() end)
    taps[#taps + 1] = sp:install_write_tap(r[1], r[2], "prof_w" .. i, function() count() end)
  end
  if syms._fpsFrames then
    local a = base + syms._fpsFrames
    taps[#taps + 1] = sp:install_write_tap(a, a, "prof_frames", function(_, data)
      if data ~= 0 then frames = frames + 1 end
    end)
  end
end

sub = emu.add_machine_frame_notifier(function()
  local now = manager.machine.time.seconds
  sp = sp or manager.machine.devices[":maincpu"].spaces["program"]
  cpu = cpu or manager.machine.devices[":maincpu"]
  if now > 600 then print("PROFILE TIMEOUT"); manager.machine:exit(); return end
  if not base then
    if now < nextSearch then return end
    local a = find()
    if not a then nextSearch = now + 2; return end
    base = a - syms.Decalage_Y
    print(string.format("PROFILE segment base $%06X", base))
    -- measure the raw frame rate: lift the game's frame cap (FrameCap),
    -- unless PROFILE_CAP=1
    if syms.FrameTicks and os.getenv("PROFILE_CAP") ~= "1" then
      sp:write_u16(base + syms.FrameTicks, 0)
    end
    return
  end
  if not t0 then
    -- start once the level has been running a little while
    if sp:read_u16(base + syms.LevelStep) < from then return end
    t0 = now
    step0 = sp:read_u16(base + syms.LevelStep)
    install()
    print(string.format("PROFILE start at %.1fs", now))
    return
  end
  if now - t0 >= secs then
    for _, t in ipairs(taps) do t:remove() end
    local f = assert(io.open(os.getenv("PROFILE_OUT"), "w"))
    local steps = sp:read_u16(base + syms.LevelStep) - step0
    f:write(string.format("base %06X\nseconds %.3f\ntotal %d\nsteps %d\nframes %d\n", base, now - t0, total, steps, frames))
    print(string.format("PROFILE %d level steps in %.1fs (%.2f per second)", steps, now - t0,
                        steps / (now - t0)))
    for pc, n in pairs(hist) do f:write(string.format("%06X %d\n", pc, n)) end
    f:close()
    print(string.format("PROFILE done: %d accesses in %.1fs", total, now - t0))
    manager.machine:exit()
  end
end)
