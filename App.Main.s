; SpaceHarrier GS — Apple IIgs GS/OS S16 application
; Porting FTA's Space Harrier (1989) one routine at a time
;
; Step 2: Compiled sprite engine — compile and draw Harrier via FTA's system

            REL
            DSK    MAINSEG

            use    Misc.Macs.s
            use    EDS.GSOS.Macs.s
            use    Util.Macs.s
            use    FTA.Macs.s
            use    Mem.Macs.s

            mx     %00

NinjaTrackerPlus EXT             ; NinjaTracker+ player segment (NTP.Player.s)

; === Build mode ===
; 1 = original demo (random scenery, scripted waves, boss, debug bullets)
; 0 = blank slate: sky, mountains, ground scroll and the Harrier only.
; The demo as it stood is also preserved at git tag demo-1.
DEMO_MODE   equ    0

; === Hardware registers ===
NEW_VIDEO_REG equ  $E0C029
SHADOW_REG    equ  $E1C035
STATEREG      equ  $E0C068  ; State Register: bit5=RAMRD, bit4=RAMWRT
KBD_DATA      equ  $E0C000
KBD_STROBE    equ  $E0C010
SHR_SCREEN    equ  $E12000
SHR_SCB       equ  $E19D00
SHR_PALETTES  equ  $E19E00

; === FTA compiled routine addresses (banks $44-$4C) ===
NEWPAGE0        equ  $0F00
TABLE_ROUT      equ  $44F100     ; dispatch table (bank $44)
Damier_Rout     equ  $450000     ; compiled checkerboard (bank $45)
TSB_Rout        equ  $450000
Buf_SCB         equ  $45FF00
Clear_Rout      equ  $460000     ; compiled clear routine (bank $46)
Man_Rout        equ  $470000     ; compiled Harrier sprites (bank $47)
Mountain_Rout   equ  $480000
ROUT0           equ  $490000
ROUT1           equ  $4A0000
ROUT2           equ  $4B0000     ; enemy slots 0-1 (32 KB each)
ESLOT_ROUT23    equ  $520000     ; enemy slots 2-3 (32 KB each; $4D is the checkerboard IMAGE)
SSLOT_ROUT01    equ  $530000     ; scenery slots 0-1 (32 KB each)
SSLOT_ROUT23    equ  $540000     ; scenery slots 2-3 (32 KB each)
Chiffre_Rout    equ  $4C0000
ROUT3           equ  $4F0000     ; dragon Face + Der
ROUT4           equ  $500000     ; dragon Mid + Back
ROUT5           equ  $4E0000     ; enemy bullet sprites

; === FTA game constants ===
Box_Lgn         equ  $1C
Box_NbLgn       equ  $C4-$1C
Box_Col         equ  $0
Box_NbCol       equ  $80
Clear_NbLgn     equ  $A8-$3C+$11-$E

; === FTA shape data addresses ===
Decor_Mountain  equ  $400000
Tree_Shape      equ  $410004
Explo_Shape     equ  $412804
Tir_Shape       equ  $414004
Pierre_Shape    equ  $414404
Chiffre_Shape   equ  $415000
Ombre_Shape     equ  $416004
Buisson_Shape   equ  $417004
Ship_Shape      equ  $418004
Trident_Shape   equ  $419004
Divers_Shape    equ  $41A204
Face_Shape      equ  $425004
Der_Shape       equ  $427004
Mid_Shape       equ  $429004
Back_Shape      equ  $435804     ; was $42B004, which overlapped MID.SHP's last 512 bytes
Robot_Shape     equ  $42C004
TirAnim_Shape   equ  $42E004
Fire_Shape      equ  $432004     ; PIC/EBULLET.SHP (tools/make_ebullet.py)
Sidebar_Data    equ  $430000

; === Shape counts ===
Nb_Tree         equ  16
Nb_Explo        equ  11
Nb_Tir          equ  11
Nb_Pierre       equ  8
Nb_Ombre        equ  8
Nb_Buisson      equ  14
Nb_Ship         equ  15
Nb_Trident      equ  9
Nb_Robot        equ  15
Nb_TirAnim      equ  15
Nb_Face         equ  16
Nb_Der          equ  16
Nb_Mid          equ  15
Nb_Back         equ  16
Nb_Fire         equ  45          ; depths 0-5 x 6 spin frames + depths 6-14
EB_SPIN_DEPTHS  equ  6           ; enemy bullets spin at depths 0-5
Nb_Shape        equ  32
Taille          equ  16

; =====================================================================
; Entry point
; =====================================================================
            phk
            plb
            sta    MyUserId
            tdc
            sta    MyDirectPage

            _MTStartUp

            jsr    ClaimMemory       ; tell GS/OS we're using these banks

            jsr    SHR_Init
            jsr    SetupLoadPalette

            sep    #$20
            lda    #$01              ; border 1 = loading assets
            jsr    SetBorder
            rep    #$20
            lda    #0                ; clear level magic: if LEVELS/L1.LVL is
            stal   LEVEL_BASE        ; missing, InitLevel sees no level and
            stal   LEVEL_BASE+2      ; runs the blank slate
            stal   FONT_BASE         ; no FONT.BIN: DrawText draws nothing
            stal   TITLE_BASE        ; no TITLE.BIN: DrawTitle draws nothing
            jsr    LoadAssets
            jsr    FontCheck         ; FONT.BIN there? (text is optional)
            jsr    TitleCheck        ; TITLE.BIN there?
            jsr    LoadMusic         ; MUSIC.NTP there? (music is optional)
            jsr    LoadSfx           ; SFX.BIN there? (sound effects are optional)

            sep    #$20
            lda    #$02              ; border 2 = checkerboard gen
            jsr    SetBorder
            rep    #$20
            jsr    ENTER

            sep    #$20
            lda    #$03              ; border 3 = compiling sprites
            jsr    SetBorder
            rep    #$20
            jsr    CompileSprites
            jsr    BuildDamier       ; faster checkerboard code (banks $55-$57)

            sep    #$20
            lda    #$04              ; border 4 = setting palettes
            jsr    SetBorder
            rep    #$20
            jsr    SetupPalettes

            sep    #$20
            lda    #$05              ; border 5 = entering game loop
            jsr    SetBorder
            rep    #$20

            ; Initialize Harrier state
            lda    #140
            sta    HarrierRow
            lda    #60
            sta    HarrierCol
            stz    Shape_Man
            stz    FrameTimer
            stz    QuitFlag
            jsr    InitObjects

            rep    #$30

            jsr    INIT_MOUSE

            ; One-time clear of SHR screen so sky pixels are color 0
            sep    #$20             ; shadowing back on (DrawCredits turned
            ldal   SHADOW_REG       ; it off for the loading)
            and    #$F7
            stal   SHADOW_REG
            rep    #$20
            jsr    ClearScreen

            ; Blit sidebar graphic from loaded SIDEBAR data to SHR screen
            ; Source: Sidebar_Data ($0D0000), 32 bytes/row × 200 rows (linear)
            ; Dest:   SHR screen, bytes 128-159 per row (160 bytes/row)
            jsr    BlitSidebar

            ; Border off: entering game loop
            sep    #$20
            lda    #$00
            jsr    SetBorder
            rep    #$20

; =====================================================================
; Game loop — erase old sprite, draw new, handle input, animate
; =====================================================================

:gameloop
            ; --- Game logic (doesn't touch screen) ---

            ; Check if player is dead
            lda    PlayerDead
            beq    :alive

            ; --- Death state: skip input, play death animation ---
            ; Check ESC only (no mouse movement)
            jsr    CheckESC
            lda    QuitFlag
            BNEL   _quit

            ; Freeze: no scenery movement, no scroll
            stz    V_X

            bra    :skipAlive

:alive
            ; Poll keyboard — movement + ESC
            jsr    HandleInput
            lda    QuitFlag
            BNEL   _quit

            ; Update horizon from Harrier's vertical position
            jsr    UpdateHorizon

            ; Move objects closer, spawn new ones
            jsr    Shape_Action

            ; Check for shooting
            jsr    Tir_Action

            ; Lateral ground scroll based on Harrier's X position
            ; FTA: Table_Vitesse[COL] gives speed -3..+3
            ; Mouse: HarrierCol 0-127, /2 → index 0-63
            lda    HarrierCol
            lsr                       ; /2 → index into Table_Vitesse
            tax
            sep    #$20
            lda    Table_Vitesse,x
            sta    V_X
            stz    V_X+1
            bpl    :vxPos
            lda    #$FF
            sta    V_X+1             ; sign-extend negative velocity
:vxPos      rep    #$20
            lda    Coordonnee_X
            clc
            adc    V_X
            sta    Coordonnee_X

:skipAlive

            ; Shift all objects by V_X so they track with the camera
            ; This makes lateral scrolling purely visual (perspective only)
            lda    V_X
            beq    :noShift        ; skip if no scroll
            ldy    #0
:shiftLoop  lda    ObjArray+S_Profondeur,y
            bmi    :shiftNext      ; inactive, skip
            lda    ObjArray+S_Coor_Hori,y
            clc
            adc    V_X
            sta    ObjArray+S_Coor_Hori,y
:shiftNext  tya
            clc
            adc    #OBJ_SIZE
            tay
            cpy    #MAX_OBJECTS*OBJ_SIZE
            bcc    :shiftLoop
:noShift

            ; Advance ground scroll (forward motion) — skip during death
            lda    PlayerDead
            bne    :noScroll
            lda    ScrollSpeed
            lsr                       ; ground step = speed / 2 (16 → 8)
            sta    _gStep
            sep    #$20
            lda    Coordonnee_Y
            sec
            sbc    _gStep
            bpl    :yok
            clc
            adc    #30                ; wrap into 0-29 range
:yok        sta    Coordonnee_Y
            rep    #$20
:noScroll

            ; --- Inhibit SHR shadowing ---
            ; All writes to aux RAM are invisible to the display.
            ; Display freezes on the previous frame's content.
            sep    #$20
            lda    #$1C              ; bits 2,3,4 = inhibit all SHR shadow regions
            stal   $E1C035
            rep    #$20

            ; Clear only what needs it (invisible — shadow inhibited):
            ; - sky/mountain rows from the highest row drawn last frame
            ;   down to the horizon (rows above it are still blank);
            ; - rows below the 60-row checkerboard.
            ; The checkerboard overwrites its own rows completely.
            ; Sky band = rows above both this frame's and last frame's
            ; mountain top. There, only last frame's sprite columns are
            ; dirty; from the band's end down to the horizon clear in full.
            lda    Ligne_Damier
            sec
            sbc    #14
            sta    MtnTop             ; this frame's mountain top row
            cmp    LastMtnTop
            bcc    :beOk
            lda    LastMtnTop
:beOk       sta    _bandEnd           ; min(MtnTop, LastMtnTop)
            sec
            sbc    LastDirtyTop
            beq    :noSkyClr
            bmi    :noSkyClr
            lda    LastDirtyTop       ; band rows LastDirtyTop.._bandEnd-1:
            ldx    #1                 ; clear last frame's sprite columns
            jsr    SkyBand
:noSkyClr   lda    Ligne_Damier
            sec
            sbc    _bandEnd
            tay                       ; full rows _bandEnd..horizon-1
            lda    _bandEnd
            jsr    ClearRows
            lda    Ligne_Damier
            clc
            adc    #60                ; first row below the checkerboard
            cmp    #200
            bcs    :noBotClr
            sta    _crTmp2
            lda    #200
            sec
            sbc    _crTmp2
            tay
            lda    _crTmp2
            jsr    ClearRows
:noBotClr
            ; This frame's highest drawn row starts at the mountain top
            ; (Print_Shape, the Harrier and the FPS readout lower it)
            lda    MtnTop
            sta    DirtyTop
            lda    #128               ; empty sky span: SkyL > SkyR
            sta    SkyL
            stz    SkyR
            ldx    #GRP_N*2-2         ; empty spans in every row group
:grpClr     sta    GrpL,x
            stz    GrpR,x
            dex
            dex
            bpl    :grpClr

            ; Set up SCBs: checker palette banding + sky gradient
            jsr    SetupDamierSCB
            jsr    SetupSkySCB

            ; Y = screen address of horizon row
            lda    Ligne_Damier
            asl
            tax
            lda    TBA,x
            tay

            ; The scroll position's checkerboard routine (BuildDamier):
            ; immediate data, so no IMAGE reads at draw time
            lda    Coordonnee_X
            and    #$0007
            asl
            asl
            tax
            lda    DmrAddr,x
            sta    _dmrJsl+1
            sep    #$20
            lda    DmrAddr+2,x
            sta    _dmrJsl+3
            rep    #$20
_dmrJsl     jsl    $000000            ; operand patched above

            ; Draw mountains — 14 rows above horizon, parallax at half speed
            ; Y = SHR address of (Ligne_Damier - 14)
            lda    Ligne_Damier
            sec
            sbc    #14
            asl
            tax
            lda    TBA,x
            tay
            ; X = Mountain_Pos/2, frame select on odd/even
            lda    Coordonnee_X
            lsr                       ; Mountain_Pos = Coordonnee_X / 2
            and    #$00FF
            lsr                       ; /2 → byte offset 0-127
            bcc    :mtnEven
            clc
            adc    #$0E00            ; odd: use second frame
:mtnEven    clc
            adc    BackdropOfs       ; the level's backdrop (BD_BASE bank)
            tax
            ; Set DBR to MOUNT data bank
            sep    #$20
            lda    #^BD_BASE
            pha
            plb
            rep    #$20
            jsl    Mountain_Rout
            ; Restore DBR
            phk
            plb

            ; Draw world objects (trees etc.) depth-sorted
            jsr    Print_Shape

            ; Draw Harrier at current position
            lda    HarrierRow
            cmp    DirtyTop
            bcs    :hDirtyOk
            sta    DirtyTop
:hDirtyOk   cmp    MtnTop
            bcs    :hSkyOk            ; not in the sky band
            lda    HarrierCol
            cmp    SkyL
            bcs    :hSkyL
            sta    SkyL
:hSkyL      clc
            adc    #16                ; Harrier is 16 bytes wide
            cmp    #128               ; clamp: the span chains end at 64 words
            bcc    :hSkyR
            lda    #128
:hSkyR      cmp    SkyR
            bcc    :hSkyOk
            sta    SkyR
:hSkyOk     lda    HarrierCol         ; its row groups (CopyLower)
            sta    _mgL
            clc
            adc    #16
            cmp    #128
            bcc    :hGrpR
            lda    #128
:hGrpR      sta    _mgR
            ldy    #48                ; every Harrier frame is 48 rows (Man_Tbl;
            lda    HarrierRow         ; not in Shape_Hauteur)
            jsr    MarkGrp
            lda    RespawnTimer       ; just got back up: blink (its area is
            beq    :hDraw             ; still marked, so the frame it skips is
            lda    AnimClock          ; cleared like any other)
            and    #2
            bne    :hSkip
:hDraw
            lda    HarrierRow
            asl
            tax
            lda    TBA,x
            clc
            adc    HarrierCol
            tay

            ; Self-modifying JSL — patched with correct frame address
            jsl    TABLE_ROUT+4       ; operand patched below
_DrawMan    equ    *-3                ; points to the 3-byte JSL operand
:hSkip

            ; --- Re-enable shadowing + TSB pass ---
            ; Re-enable SHR shadowing, then "touch" every byte in the play
            ; area to force the shadow copy from aux RAM → display ($E1).
            ; TSB dp with A=0 reads each byte and writes it back unchanged;
            ; the write triggers the hardware shadow copy.
            rep    #$30
            inc    AnimClock          ; sprite animations (every frame)
            jsr    UpdateFPS          ; debug FPS readout (F toggles)
            jsr    UpdateText         ; level messages (TEXT events)
            jsr    FrameCap           ; no faster than FrameTicks per frame
            jsr    WaitVBL            ; sync before revealing new frame
            sep    #$20
            lda    #$00
            stal   $E1C035            ; re-enable shadowing
            rep    #$20
            ; Copy rows that changed: from the highest row drawn this frame
            ; or last frame (last frame's sprites were cleared this frame)
            ; Sky band: this and last frame's sprite columns (SkyBand)
            lda    DirtyTop
            cmp    LastDirtyTop
            bcc    :tsbTop
            lda    LastDirtyTop
:tsbTop     sta    _crTmp2            ; first changed row
            lda    _bandEnd
            sec
            sbc    _crTmp2
            beq    :noSkyTsb
            bmi    :noSkyTsb
            lda    _crTmp2
            ldx    #0                 ; copy
            jsr    SkyBand
:noSkyTsb   jsr    CopyLower          ; mountains, ground: rows or spans
            lda    DirtyTop
            sta    LastDirtyTop
            lda    SkyL
            sta    LastSkyL
            lda    SkyR
            sta    LastSkyR
            lda    MtnTop
            sta    LastMtnTop

            ; Hit flash: show red border while timer active
            lda    HitFlashTimer
            beq    :noFlash
            dec
            sta    HitFlashTimer
            sep    #$20
            lda    #$01              ; red border
            jsr    SetBorder
            rep    #$20
            bra    :flashDone
:noFlash    sep    #$20
            rep    #$20
            lda    Invincible
            beq    :normBord
            sep    #$20
            lda    #$0C              ; green border = invincible
            jsr    SetBorder
            rep    #$20
            bra    :flashDone
:normBord   sep    #$20
            lda    #$00              ; black border (normal)
            jsr    SetBorder
            rep    #$20
:flashDone

            ; Animate Harrier sprite
            lda    PlayerDead
            bne    :deathAnim
            lda    RespawnTimer       ; grace period after getting back up
            beq    :rtDone
            dec    RespawnTimer
:rtDone

            ; Select frame based on position (arcade-style)
            lda    HarrierRow
            cmp    #130               ; on/near ground?
            bcc    :airborne

            ; --- Ground: walking cycle frames 0-7 ---
            lda    FrameTimer
            inc
            sta    FrameTimer
            and    #$0003             ; new frame every 4 VBLs
            BNEL   :noAnim
            lda    Shape_Man
            cmp    #8                 ; if not in walk range, reset
            bcs    :resetWalk
            inc
            cmp    #8
            bcc    :setFrame
:resetWalk  lda    #0
:setFrame   sta    Shape_Man
            brl    :noAnim

            ; --- Airborne: select pose by position ---
:airborne   lda    HarrierRow
            cmp    #60                ; high up threshold
            bcs    :notHigh

            ; High up: check lateral
            lda    V_X
            bmi    :highLeft
            beq    :highCenter
            lda    #11                ; high + right
            bra    :setFly
:highLeft   lda    #12                ; high + left
            bra    :setFly
:highCenter lda    #10                ; high + center
            bra    :setFly

:notHigh    ; Normal altitude: check lateral
            lda    V_X
            bmi    :flyLeft
            beq    :flyCenter
            lda    #8                 ; leaning right
            bra    :setFly
:flyLeft    lda    #9                 ; leaning left
            bra    :setFly
:flyCenter  lda    #10                ; center flying
:setFly     sta    Shape_Man
            brl    :noAnim

            ; Death animation: cycle frames 13-18, then respawn
:deathAnim  lda    DeathTimer
            dec
            sta    DeathTimer
            bne    :deathCont
            ; Death over — respawn
            stz    PlayerDead
            stz    Shape_Man          ; back to frame 0 (running)
            lda    #SFX_GETREADY
            jsr    PlaySfx
            lda    #140               ; reset to default height
            sta    HarrierRow
            lda    #RESPAWN_GRACE     ; can't be hit again straight away
            sta    RespawnTimer
            bra    :noAnim
:deathCont  ; Fall toward ground
            lda    HarrierRow
            cmp    #145               ; ground level during death
            bcs    :atGround
            clc
            adc    #4                 ; fall speed: 4 pixels/frame
            cmp    #145
            bcc    :setRow
            lda    #145               ; clamp to ground
:setRow     sta    HarrierRow
:atGround
            ; Once on the ground, hold frame 17 then recover with 18
            lda    HarrierRow
            cmp    #145
            bcc    :deathFalling
            ; On ground: show frame 17 (landed), then 18 (crouch-up)
            lda    DeathTimer
            cmp    #16                ; last 16 frames = recovery
            bcs    :holdLanded
            lda    #18                ; crouch-up frame
            sta    Shape_Man
            bra    :noAnim
:holdLanded lda    #17                ; hold landed pose
            sta    Shape_Man
            bra    :noAnim

            ; Still falling: cycle frames 13-17
:deathFalling
            lda    FrameTimer
            inc
            sta    FrameTimer
            and    #$0007
            bne    :noAnim
            lda    Shape_Man
            inc
            cmp    #18                ; past frame 17?
            bcc    :deathSet
            lda    #13                ; loop back
:deathSet   sta    Shape_Man
:noAnim

            ; Update JSL target: TABLE_ROUT + (Shape_Man+1)*4
            lda    Shape_Man
            inc                       ; +1 because entry 0 is unused
            asl
            asl                       ; *4
            clc
            adc    #TABLE_ROUT
            sta    _DrawMan
            sep    #$20
            lda    #^TABLE_ROUT
            sta    _DrawMan+2
            rep    #$20

            jmp    :gameloop
_quit

DoQuit      jsr    StopMusic
            jsr    SHR_Off
            _MTShutDown
            _QuitGS qtRec
            brk    $00

; =====================================================================
; FPS counter (debug). F toggles it. Counts game frames against the
; system tick counter (GetTick, 60 Hz) over ~2 s windows and draws the
; result, e.g. "15.2", in the top-left of the sky. Drawn into the shadow
; buffer (bank $01) after everything else, before TSBScreen copies it.
; =====================================================================
FPS_WINDOW  equ    120               ; ticks per measurement (2 s)
FPS_ROW     equ    3
; Text (DrawText): FONT.BIN from tools/font.py, 64 glyphs of 8x8 pixels
FONT_BASE   equ    $40F000          ; bank $40, after the mountain data
FONT_HDR    equ    4                ; 'FN', first char, count
TITLE_BASE  equ    $4A0000          ; TITLE.BIN, the title font (bank $4A, free)
TITLE_BANK  equ    $4A
TITLE_HDR   equ    6                ; 'TF', first char, count, cell bytes, rows
TITLE_ROWS  equ    18               ; tools/font.py TITLE_H
TITLE_ADV   equ    9                ; bytes from one letter to the next
TITLE_CELL  equ    10               ; cell width in bytes (5 words a row)
MSG_MAX     equ    4                ; on-screen messages at once (TEXT events)
MSG_CHARS   equ    32               ; characters per message (the play area's width)
MSG_STRIDE  equ    MSG_CHARS+2      ; MsgText bytes per message (zero end, pad)
FPS_COL     equ    4
FPS_OFFSET  equ    FPS_ROW*160+FPS_COL ; screen row 3, byte column 4

UpdateFPS
            rep    #$30
            pha
            pha
            _GetTick
            pla                      ; ticks, low word
            sta    _fpsNow
            pla                      ; high word (not needed)
            lda    _fpsStarted
            bne    :ufRun
            lda    _fpsNow           ; first frame: start the window
            sta    _fpsStart
            stz    _fpsFrames
            inc    _fpsStarted
            bra    :ufDraw
:ufRun      inc    _fpsFrames
            lda    _fpsNow
            sec
            sbc    _fpsStart         ; elapsed ticks (wraps correctly)
            cmp    #FPS_WINDOW
            bcc    :ufDraw
            sta    _dvD              ; divisor = elapsed ticks
            ; fps*10 = frames * 600 / elapsed   (600 = 512+64+16+8)
            lda    _fpsFrames
            cmp    #109              ; keep frames*600 within 16 bits
            bcc    :ufFrOk
            lda    #109
:ufFrOk     asl
            asl
            asl
            sta    _fpsTmp           ; *8
            asl
            sta    _fpsTmp2          ; *16
            asl
            asl
            sta    _dvN              ; *64
            asl
            asl
            asl                      ; *512
            clc
            adc    _dvN
            clc
            adc    _fpsTmp2
            clc
            adc    _fpsTmp
            sta    _dvN
            jsr    Div16             ; _dvN = fps * 10
            lda    _dvN
            sta    FpsTenths
            stz    _fpsFrames
            lda    _fpsNow
            sta    _fpsStart
:ufDraw     lda    ShowFPS
            beq    :ufOff
            jsr    DrawFPS           ; every frame (rows may have been cleared)
            lda    FpsTenths
            cmp    _fpsShown
            beq    :ufRts            ; display already shows this value
            sta    _fpsShown
            bra    :ufDirty
:ufOff      lda    _fpsShown
            cmp    #$FFFF
            beq    :ufRts            ; already erased
            lda    #$FFFF
            sta    _fpsShown
            jsr    BlankFPS
:ufDirty    lda    #FPS_ROW          ; make sure its cells get copied
            cmp    DirtyTop
            bcs    :ufTop
            sta    DirtyTop
:ufTop      lda    #FPS_COL
            cmp    SkyL
            bcs    :ufL
            sta    SkyL
:ufL        lda    #FPS_COL+8        ; four glyphs x 2 bytes
            cmp    SkyR
            bcc    :ufGrp
            sta    SkyR
:ufGrp      lda    #FPS_COL
            sta    _mgL
            lda    #FPS_COL+8
            sta    _mgR
            ldy    #8
            lda    #FPS_ROW
            jsr    MarkGrp
:ufRts      rts

; UpdateText — draw every active message (TEXT events, LevelText) and
; count its frames down. Text has to be drawn every frame: the frame
; after a message stops, the clear of last frame's dirty rows and columns
; removes it. Each message's cells are marked dirty (DirtyTop, SkyL/SkyR)
; so they get copied to the screen.
UpdateText
            ldx    #0
:utLoop     lda    MsgTimer,x
            BEQL   :utNext          ; free
            cmp    #$FFFF
            beq    :utDraw          ; stays until replaced
            dec                     ; (drawn this frame either way: "frames"
            sta    MsgTimer,x       ; is how many frames it shows)
:utDraw     stx    _utIdx
            lda    MsgColr,x
            sta    _txCol
            txa                     ; Y = MsgText + index * MSG_STRIDE
            lsr
            tay
            lda    #MsgText
:utTxt      dey
            bmi    :utTxtOk
            clc
            adc    #MSG_STRIDE
            bra    :utTxt
:utTxtOk    tay
            lda    MsgFont,x
            bne    :utTitle
            lda    MsgOff,x
            tax
            jsr    DrawText
            bra    :utDrawn
:utTitle    lda    MsgOff,x
            tax
            jsr    DrawTitle
:utDrawn    ldx    _utIdx
            lda    MsgRow,x         ; mark its cells for copying
            cmp    DirtyTop
            bcs    :utTop
            sta    DirtyTop
:utTop      lda    MsgL,x
            cmp    SkyL
            bcs    :utL
            sta    SkyL
:utL        lda    MsgR,x
            cmp    SkyR
            bcc    :utGrp
            sta    SkyR
:utGrp      lda    MsgL,x
            sta    _mgL
            lda    MsgR,x
            sta    _mgR
            ldy    #8
            lda    MsgFont,x
            beq    :utH
            ldy    #TITLE_ROWS
:utH        lda    MsgRow,x
            jsr    MarkGrp
            ldx    _utIdx
:utNext     inx
            inx
            cpx    #MSG_MAX*2
            BCCL   :utLoop
            rts

; LevelText — TEXT event at LEVEL_BASE+X: row, byte column, colour, pad,
; frames (word, 0 = stays), then the zero-terminated text. It replaces
; the message on the same row, else takes a free one (none free: dropped).
; Empty text clears the row.
LevelText
            stx    _ltEvt
            ldal   LEVEL_BASE+4,x   ; row
            and    #$00FF
            sta    _ltRow
            ldy    #$FFFF           ; Y = free entry found
            ldx    #0
:ltFind     lda    MsgTimer,x
            bne    :ltUsed
            cpy    #$FFFF
            bne    :ltFNext
            txy                     ; first free entry
            bra    :ltFNext
:ltUsed     lda    MsgRow,x
            cmp    _ltRow
            beq    :ltHave          ; same row: replace it
:ltFNext    inx
            inx
            cpx    #MSG_MAX*2
            bcc    :ltFind
            cpy    #$FFFF
            BEQL   :ltRts           ; all in use: dropped
            tyx
:ltHave     stx    _utIdx
            lda    _ltRow
            sta    MsgRow,x
            asl                     ; screen offset = row * 160 + column
            asl
            asl
            asl
            asl
            sta    _ltTmp           ; row * 32
            asl
            asl
            clc
            adc    _ltTmp           ; row * 160
            sta    _ltTmp
            ldx    _ltEvt
            ldal   LEVEL_BASE+5,x   ; column
            and    #$00FF
            ldx    _utIdx
            sta    MsgL,x
            clc
            adc    _ltTmp
            sta    MsgOff,x
            ldx    _ltEvt
            ldal   LEVEL_BASE+6,x   ; colour 0-15 -> nibble in all 4 places
            and    #$000F
            sta    _ltTmp
            asl
            asl
            asl
            asl
            ora    _ltTmp
            sta    _ltTmp
            xba
            ora    _ltTmp
            ldx    _utIdx
            sta    MsgColr,x
            ldx    _ltEvt
            ldal   LEVEL_BASE+7,x   ; flags: bit 0 = title font
            and    #$0001
            ldx    _utIdx
            sta    MsgFont,x
            ldx    _ltEvt
            ldal   LEVEL_BASE+8,x   ; frames
            bne    :ltTime
            lda    #$FFFF           ; 0: stays until replaced
:ltTime     ldx    _utIdx
            sta    MsgTimer,x
            txa                     ; Y = MsgText + index * MSG_STRIDE
            lsr
            tay
            lda    #MsgText
:ltTxt      dey
            bmi    :ltTxtOk
            clc
            adc    #MSG_STRIDE
            bra    :ltTxt
:ltTxtOk    tay
            sty    _ltTmp           ; start of the copy
            ldx    _ltEvt
            sep    #$20
            mx     %10
:ltCopy     ldal   LEVEL_BASE+10,x
            sta    0,y
            beq    :ltEnd
            inx
            iny
            tya
            sec
            sbc    _ltTmp
            cmp    #MSG_CHARS
            bcc    :ltCopy
            lda    #0
            sta    0,y              ; too long: cut at MSG_CHARS
:ltEnd      rep    #$20
            mx     %00
            tya
            sec
            sbc    _ltTmp           ; characters
            beq    :ltNone
            ldx    _utIdx
            ldy    MsgFont,x
            bne    :ltTW
            asl
            asl                     ; 4 bytes each
            bra    :ltW
:ltTW       sta    _ltTmp           ; title: 9 bytes each, the last cell 10
            asl
            asl
            asl
            clc
            adc    _ltTmp
            inc
:ltW        clc
            adc    MsgL,x
            cmp    #129
            bcc    :ltR
            lda    #128
:ltR        sta    MsgR,x
            rts
:ltNone     ldx    _utIdx
            stz    MsgTimer,x       ; empty text: clear the row
:ltRts      rts

; DrawText — draw the zero-terminated string at Y (data bank) at screen
; byte offset X (from $2000 in the shadow buffer): 8x8 cells, 4 bytes
; (8 pixels) per character, colour _txCol (the colour nibble repeated:
; $FFFF = 15). Only the glyph's ink pixels change, so it draws over
; whatever is there; with _txErase set, every pixel of each cell gets
; _txCol instead. Lowercase draws as uppercase. Characters outside 32-95,
; or all of them when FONT.BIN didn't load, leave the cell as it was.
DrawText
            stx    _txScr
:dtChar     lda    0,y
            and    #$00FF
            BEQL   :dtDone
            iny
            phy
            ldx    _txErase
            bne    :dtBlank
            ldx    FontOk
            BEQL   :dtNext          ; no font loaded
            cmp    #'a'
            bcc    :dtUp
            cmp    #'z'+1
            bcs    :dtUp
            sec
            sbc    #$20             ; lowercase -> uppercase
:dtUp       sec
            sbc    #32              ; first character in the font
            cmp    #64
            BCSL   :dtNext          ; not in the font
            asl
            asl
            asl
            asl
            asl                     ; x 32 bytes per glyph
            tay                     ; Y = glyph offset in FontData
:dtBlank    ldx    _txScr
            lda    #8
            sta    _txRows
:dtRow      lda    #$FFFF           ; erase: the whole cell
            ldx    _txErase
            bne    :dtM0
            lda    FontData,y
:dtM0       sta    _txMask
            ldx    _txScr
            eor    #$FFFF
            andl   $012000,x
            sta    _txTmp
            lda    _txMask
            and    _txCol
            ora    _txTmp
            stal   $012000,x
            lda    #$FFFF
            ldx    _txErase
            bne    :dtM1
            lda    FontData+2,y
:dtM1       sta    _txMask
            ldx    _txScr
            eor    #$FFFF
            andl   $012002,x
            sta    _txTmp
            lda    _txMask
            and    _txCol
            ora    _txTmp
            stal   $012002,x
            iny
            iny
            iny
            iny
            txa
            clc
            adc    #160             ; next screen row
            sta    _txScr
            dec    _txRows
            bne    :dtRow
            lda    _txScr
            sec
            sbc    #160*8           ; back to the cell's top row
            sta    _txScr
:dtNext     lda    _txScr
            clc
            adc    #4               ; next cell
            sta    _txScr
            ply
            brl    :dtChar
:dtDone     rts

; DrawTitle — draw the zero-terminated string at Y (data bank) at screen
; byte offset X in the title font (TITLE.BIN, tools/font.py): 20 x 18
; pixel cells in their own colours, a letter every TITLE_ADV bytes. Each
; glyph row is 5 words of (mask, data): screen AND mask OR data, and a word
; whose mask is $FFFF (all transparent) is skipped. The glyphs stay in
; bank TITLE_BANK: the data bank is switched to it while one is drawn
; (the row count is on the stack). Lowercase draws as uppercase;
; characters outside 32-95, or all of them when TITLE.BIN didn't load,
; leave the cell as it was. Up to TITLE_ROWS rows from X must be on screen.
DrawTitle
            stx    _txScr
:tiChar     lda    0,y
            and    #$00FF
            BEQL   :tiDone
            iny
            phy
            ldx    TitleOk
            BEQL   :tiNext          ; no title font loaded
            cmp    #'a'
            bcc    :tiUp
            cmp    #'z'+1
            bcs    :tiUp
            sec
            sbc    #$20             ; lowercase -> uppercase
:tiUp       sec
            sbc    #32              ; first character in the font
            cmp    #64
            BCSL   :tiNext          ; not in the font
            asl
            tax
            ldal   TITLE_BASE+TITLE_HDR,x ; the glyph's offset (0 = blank)
            BEQL   :tiNext
            tay
            ldx    _txScr
            phb
            pea    TITLE_BANK*$101
            plb
            plb                     ; data bank = the glyphs' bank
            pea    TITLE_ROWS
:tiRow      lda    |0,y
            cmp    #$FFFF
            beq    :tiW1
            andl   $012000,x
            ora    |2,y
            stal   $012000,x
:tiW1       lda    |4,y
            cmp    #$FFFF
            beq    :tiW2
            andl   $012002,x
            ora    |6,y
            stal   $012002,x
:tiW2       lda    |8,y
            cmp    #$FFFF
            beq    :tiW3
            andl   $012004,x
            ora    |10,y
            stal   $012004,x
:tiW3       lda    |12,y
            cmp    #$FFFF
            beq    :tiW4
            andl   $012006,x
            ora    |14,y
            stal   $012006,x
:tiW4       lda    |16,y
            cmp    #$FFFF
            beq    :tiW5
            andl   $012008,x
            ora    |18,y
            stal   $012008,x
:tiW5       tya
            clc
            adc    #TITLE_CELL*2    ; next glyph row (5 x mask + data)
            tay
            txa
            clc
            adc    #160             ; next screen row
            tax
            lda    1,s
            dec
            sta    1,s
            bne    :tiRow
            pla
            plb                     ; back to the code's data bank
:tiNext     lda    _txScr
            clc
            adc    #TITLE_ADV       ; next letter
            sta    _txScr
            ply
            brl    :tiChar
:tiDone     rts

; TitleCheck — TitleOk = 1 if TITLE.BIN loaded (its 'TF' magic is there)
TitleCheck
            stz    TitleOk
            ldal   TITLE_BASE
            cmp    #$4654           ; 'TF'
            bne    :tcRts
            inc    TitleOk
:tcRts      rts

TitleOk     da     0

; FontCheck — if FONT.BIN loaded (its 'FN' magic is there), copy its
; glyphs to FontData (here in the data bank, so DrawText can index them
; with Y while X walks the screen) and set FontOk
FontCheck
            stz    FontOk
            ldal   FONT_BASE
            cmp    #$4E46           ; 'FN'
            bne    :fcRts
            ldx    #0
:fcCopy     ldal   FONT_BASE+FONT_HDR,x
            sta    FontData,x
            inx
            inx
            cpx    #64*32
            bcc    :fcCopy
            inc    FontOk
:fcRts      rts

MsgTimer    ds     MSG_MAX*2        ; frames left (0 = free, $FFFF = stays)
MsgOff      ds     MSG_MAX*2        ; screen offset of the first cell
MsgColr     ds     MSG_MAX*2        ; colour nibble x 4
MsgFont     ds     MSG_MAX*2        ; 0 = FONT.BIN (DrawText), 1 = TITLE.BIN (DrawTitle)
MsgRow      ds     MSG_MAX*2        ; top row (dirty marking, same-row replace)
MsgL        ds     MSG_MAX*2        ; byte columns [MsgL, MsgR)
MsgR        ds     MSG_MAX*2
MsgText     ds     MSG_MAX*MSG_STRIDE
_utIdx      ds     2
_ltEvt      ds     2
_ltRow      ds     2
_ltTmp      ds     2
FontOk      da     0
_txScr      ds     2
_txCol      ds     2
_txMask     ds     2
_txTmp      ds     2
_txRows     ds     2
_txErase    da     0
FontData    ds     64*32            ; 64 glyphs x 8 rows x 4 bytes

; BlankFPS — erase the four glyph cells
BlankFPS
            ldx    #FPS_OFFSET
            ldy    #4
:bfLoop     phy
            lda    #11
            jsr    DrawGlyph
            ply
            inx
            inx
            dey
            bne    :bfLoop
            rts

; DrawFPS — draw FpsTenths as "NN.N" (leading zero suppressed). Digits
; are worked out only when the value changes (Div16 is not cheap).
DrawFPS
            lda    FpsTenths
            cmp    _fpsCached
            beq    :dfDraw
            sta    _fpsCached
            jsr    FpsDigits
:dfDraw     ldx    #FPS_OFFSET
            lda    _fpsG0
            jsr    DrawGlyph
            inx
            inx
            lda    _fpsG1
            jsr    DrawGlyph
            inx
            inx
            lda    #10               ; '.'
            jsr    DrawGlyph
            inx
            inx
            lda    _fpsG3
            jsr    DrawGlyph
            rts

; FpsDigits — FpsTenths -> glyph indices _fpsG0 (tens, 11 = blank),
; _fpsG1 (ones), _fpsG3 (tenths)
FpsDigits
            lda    FpsTenths
            cmp    #1000
            bcc    :dfOk
            lda    #999
:dfOk       sta    _dvN
            lda    #10
            sta    _dvD
            jsr    Div16             ; _dvN = whole fps, _dvR = tenths
            lda    _dvR
            sta    _fpsDTenth
            jsr    Div16             ; _dvN = tens, _dvR = ones (divisor still 10)
            lda    _dvN
            bne    :fdTens
            lda    #11               ; leading zero: blank glyph
:fdTens     sta    _fpsG0
            lda    _dvR
            sta    _fpsG1
            lda    _fpsDTenth
            sta    _fpsG3
            rts

; DrawGlyph — A = glyph (0-9 digits, 10 = '.'), X = screen offset from
; $2000 in the shadow buffer. Glyph: 5 rows x 2 bytes (3 pixels + gap).
DrawGlyph
            phx
            asl                      ; *2
            sta    _fpsTmp
            asl
            asl                      ; *8
            clc
            adc    _fpsTmp           ; *10 bytes per glyph
            tay
            lda    #5
            sta    _fpsRows
:dgRow      lda    FpsFont,y         ; two bytes = four pixels
            stal   $012000,x
            iny
            iny
            txa
            clc
            adc    #160              ; next screen row
            tax
            dec    _fpsRows
            bne    :dgRow
            plx
            rts

; Div16 — unsigned _dvN / _dvD → quotient in _dvN, remainder in _dvR
Div16
            stz    _dvR
            ldx    #16
:d16Loop    asl    _dvN
            rol    _dvR
            lda    _dvR
            sec
            sbc    _dvD
            bcc    :d16Skip
            sta    _dvR
            inc    _dvN
:d16Skip    dex
            bne    :d16Loop
            rts

; 3x5 digit font, colour 1 (black in the sky palettes). 10 bytes/glyph.
FpsFont
            hex    11101010101010101110 ; '0'
            hex    01001100010001001110 ; '1'
            hex    11100010111010001110 ; '2'
            hex    11100010111000101110 ; '3'
            hex    10101010111000100010 ; '4'
            hex    11101000111000101110 ; '5'
            hex    11101000111010101110 ; '6'
            hex    11100010010001000100 ; '7'
            hex    11101010111010101110 ; '8'
            hex    11101010111000101110 ; '9'
            hex    00000000000000000100 ; '.'
            hex    00000000000000000000 ; blank

ShowFPS     da     1                 ; 1 = show FPS readout (F toggles)
_fpsShown   da     $FFFE             ; value last drawn ($FFFF = erased)
DirtyTop    da     0                 ; highest row drawn this frame
LastDirtyTop da    0                 ; ... last frame (0: first frame copies all)
_crDP       ds     2
MtnTop      ds     2                 ; mountain top row this frame
LastMtnTop  da     0                 ; ... last frame (0: first frame full)
SkyL        ds     2                 ; sky-band dirty columns [SkyL, SkyR)
SkyR        ds     2
LastSkyL    da     0                 ; ... last frame (first frame: full width)
LastSkyR    da     128
_bandEnd    ds     2
; Row groups (CopyLower): 8-row bands, each with the columns drawn into it
; this frame and last [GrpL, GrpR) (bytes; empty when L >= R)
GRP_N       equ    25
GrpL        ds     GRP_N*2
GrpR        ds     GRP_N*2
LastGrpL    ds     GRP_N*2
LastGrpR    ds     GRP_N*2
GndValid    da     0                 ; 1 once the display holds a full frame
LastCamX    ds     2                 ; Coordonnee_X, Ligne_Damier, BackdropOfs
LastLigne   ds     2                 ; ... of the last frame
LastBdOfs   ds     2
_mgL        ds     2
_mgR        ds     2
_mgTop      ds     2
_mgEnd      ds     2
_clRow      ds     2
_clEnd      ds     2
_fpsCached  da     $FFFF
_fpsG0      ds     2
_fpsG1      ds     2
_fpsG3      ds     2
_crTmp      ds     2
_crTmp2     ds     2
FpsTenths   da     0                 ; last measured fps * 10
_fpsNow     ds     2
_fpsStart   ds     2
_fpsStarted ds     2
_fpsFrames  ds     2
_fpsTmp     ds     2
_fpsTmp2    ds     2
_fpsRows    ds     2
_fpsDTenth  ds     2
_dvN        ds     2
_dvD        ds     2
_dvR        ds     2

; =====================================================================
; FrameCap — hold the frame rate down. Everything in the game moves a
; fixed amount per frame, so the game's speed follows the frame rate:
; without a cap, light scenes (still ground) ran much faster than busy
; ones. Waits until FrameTicks system ticks (60 Hz, GetTick) have passed
; since the last frame was shown. A frame that took longer goes at once.
; FrameTicks 3 = at most 20 frames/s; 0 = no cap (tools/profile.sh).
; =====================================================================
FrameCap
:fcWait     pha
            pha
            _GetTick
            pla                       ; ticks, low word
            sta    _fcNow
            pla
            lda    _fcNow
            sec
            sbc    LastShowTick       ; ticks since the last frame (wraps)
            cmp    FrameTicks
            bcc    :fcWait
            lda    _fcNow
            sta    LastShowTick
            rts

FrameTicks  da     3                 ; ticks per frame at least (20 fps)
LastShowTick da    0
_fcNow      ds     2

; =====================================================================
; WaitVBL — wait for vertical blanking period
; =====================================================================
WaitVBL
            sep    #$20
:notVBL     ldal   $E0C019
            bmi    :notVBL           ; wait while bit 7=1 (display active)
            rep    #$20
            rts

; =====================================================================
; BlitSidebar — copy sidebar graphic to right 32 bytes of each SHR row
;
; Source: Sidebar_Data ($0D0000), 32 bytes/row × 200 rows (linear)
; Dest:   SHR screen $E12000, bytes 128-159 per row
; Uses X for long indexed loads; saves X, switches to screen X, writes
; =====================================================================
BlitSidebar
            stz    _sbSrcOff          ; source offset in Sidebar_Data
            stz    _sbDstOff          ; dest offset in SHR screen
            lda    #200
            sta    _sbCount
:sbRow
            ; Phase 1: load 16 words from source via LDAL,X into temp
            ldx    _sbSrcOff
            ldal   Sidebar_Data+0,x
            sta    _sbTmp+0
            ldal   Sidebar_Data+2,x
            sta    _sbTmp+2
            ldal   Sidebar_Data+4,x
            sta    _sbTmp+4
            ldal   Sidebar_Data+6,x
            sta    _sbTmp+6
            ldal   Sidebar_Data+8,x
            sta    _sbTmp+8
            ldal   Sidebar_Data+10,x
            sta    _sbTmp+10
            ldal   Sidebar_Data+12,x
            sta    _sbTmp+12
            ldal   Sidebar_Data+14,x
            sta    _sbTmp+14
            ldal   Sidebar_Data+16,x
            sta    _sbTmp+16
            ldal   Sidebar_Data+18,x
            sta    _sbTmp+18
            ldal   Sidebar_Data+20,x
            sta    _sbTmp+20
            ldal   Sidebar_Data+22,x
            sta    _sbTmp+22
            ldal   Sidebar_Data+24,x
            sta    _sbTmp+24
            ldal   Sidebar_Data+26,x
            sta    _sbTmp+26
            ldal   Sidebar_Data+28,x
            sta    _sbTmp+28
            ldal   Sidebar_Data+30,x
            sta    _sbTmp+30
            ; Phase 2: store temp to SHR screen via STAL,X
            ldx    _sbDstOff
            lda    _sbTmp+0
            stal   $E12000+128,x
            lda    _sbTmp+2
            stal   $E12000+130,x
            lda    _sbTmp+4
            stal   $E12000+132,x
            lda    _sbTmp+6
            stal   $E12000+134,x
            lda    _sbTmp+8
            stal   $E12000+136,x
            lda    _sbTmp+10
            stal   $E12000+138,x
            lda    _sbTmp+12
            stal   $E12000+140,x
            lda    _sbTmp+14
            stal   $E12000+142,x
            lda    _sbTmp+16
            stal   $E12000+144,x
            lda    _sbTmp+18
            stal   $E12000+146,x
            lda    _sbTmp+20
            stal   $E12000+148,x
            lda    _sbTmp+22
            stal   $E12000+150,x
            lda    _sbTmp+24
            stal   $E12000+152,x
            lda    _sbTmp+26
            stal   $E12000+154,x
            lda    _sbTmp+28
            stal   $E12000+156,x
            lda    _sbTmp+30
            stal   $E12000+158,x
            ; Advance offsets
            lda    _sbSrcOff
            clc
            adc    #32                ; 32 bytes per sidebar row
            sta    _sbSrcOff
            lda    _sbDstOff
            clc
            adc    #160               ; 160 bytes per screen row
            sta    _sbDstOff
            dec    _sbCount
            beq    :sbDone
            brl    :sbRow
:sbDone     rts

_sbSrcOff   ds     2
_sbDstOff   ds     2
_sbCount    ds     2
_sbTmp      ds     32

; =====================================================================
; ClearScreen — clear full SHR screen via STAL
; Temporary — will be replaced by FTA's compiled Clear_Rout
; =====================================================================
ClearScreen
            lda    #0                 ; whole play area: rows 0-199
            ldy    #200
; ClearRows — clear play-area rows. A = first row (0-199), Y = row count
ClearRows
            cpy    #0
            bne    :crGo
            rts
:crGo       asl
            tax
            lda    TBA,x              ; shadow-buffer address of first row
            sta    _crDP
            ldal   $E1C068
            ora    #$30               ; enable RAMRD+RAMWRT
            stal   $E1C068

            lda    _crDP
            tcd                       ; DP = first row
            tyx                       ; X = rows to clear

:row        stz    $00
            stz    $02
            stz    $04
            stz    $06
            stz    $08
            stz    $0A
            stz    $0C
            stz    $0E
            stz    $10
            stz    $12
            stz    $14
            stz    $16
            stz    $18
            stz    $1A
            stz    $1C
            stz    $1E
            stz    $20
            stz    $22
            stz    $24
            stz    $26
            stz    $28
            stz    $2A
            stz    $2C
            stz    $2E
            stz    $30
            stz    $32
            stz    $34
            stz    $36
            stz    $38
            stz    $3A
            stz    $3C
            stz    $3E
            stz    $40
            stz    $42
            stz    $44
            stz    $46
            stz    $48
            stz    $4A
            stz    $4C
            stz    $4E
            stz    $50
            stz    $52
            stz    $54
            stz    $56
            stz    $58
            stz    $5A
            stz    $5C
            stz    $5E
            stz    $60
            stz    $62
            stz    $64
            stz    $66
            stz    $68
            stz    $6A
            stz    $6C
            stz    $6E
            stz    $70
            stz    $72
            stz    $74
            stz    $76
            stz    $78
            stz    $7A
            stz    $7C
            stz    $7E               ; 64 STZ = 128 bytes = play area only
            tdc
            clc
            adc    #$A0              ; next row
            tcd
            dex
            beq    :clrDone
            brl    :row
:clrDone

            lda    #0
            tcd                       ; restore DP = 0
            ldal   $E1C068
            and    #$FFCF            ; disable RAMRD+RAMWRT
            stal   $E1C068
            rts

; =====================================================================
; TSBScreen — force shadow copy of play area (aux RAM → $E1 display)
;
; Uses TSB dp with A=0 to read-modify-write every byte in the play area.
; With shadowing enabled, each write triggers the hardware copy to $E1.
; This makes the frame visible on the display.
; =====================================================================
TSBScreen
            lda    #0                 ; whole play area
; TSBRows — copy rows A..199 to the display (rows above are unchanged)
TSBRows
            sta    _crTmp
            asl
            tax
            lda    TBA,x
            sta    _crDP
            lda    #200
            sec
            sbc    _crTmp
            sta    _crTmp             ; rows to copy
            ldal   $E1C068
            ora    #$30               ; enable RAMRD+RAMWRT
            stal   $E1C068

            lda    _crDP
            tcd
            ldx    _crTmp
            lda    #0                 ; A=0: TSB won't change data

:trow       tsb    $00
            tsb    $02
            tsb    $04
            tsb    $06
            tsb    $08
            tsb    $0A
            tsb    $0C
            tsb    $0E
            tsb    $10
            tsb    $12
            tsb    $14
            tsb    $16
            tsb    $18
            tsb    $1A
            tsb    $1C
            tsb    $1E
            tsb    $20
            tsb    $22
            tsb    $24
            tsb    $26
            tsb    $28
            tsb    $2A
            tsb    $2C
            tsb    $2E
            tsb    $30
            tsb    $32
            tsb    $34
            tsb    $36
            tsb    $38
            tsb    $3A
            tsb    $3C
            tsb    $3E
            tsb    $40
            tsb    $42
            tsb    $44
            tsb    $46
            tsb    $48
            tsb    $4A
            tsb    $4C
            tsb    $4E
            tsb    $50
            tsb    $52
            tsb    $54
            tsb    $56
            tsb    $58
            tsb    $5A
            tsb    $5C
            tsb    $5E
            tsb    $60
            tsb    $62
            tsb    $64
            tsb    $66
            tsb    $68
            tsb    $6A
            tsb    $6C
            tsb    $6E
            tsb    $70
            tsb    $72
            tsb    $74
            tsb    $76
            tsb    $78
            tsb    $7A
            tsb    $7C
            tsb    $7E               ; 64 TSB = 128 bytes = play area only
            ; advance to next row
            tdc
            clc
            adc    #$A0
            tcd
            lda    #0                 ; reset A for next row
            dex
            beq    :tsbDone
            brl    :trow
:tsbDone
            lda    #0
            tcd                       ; restore DP = 0
            ldal   $E1C068
            and    #$FFCF            ; disable RAMRD+RAMWRT
            stal   $E1C068
            rts

; =====================================================================
; Span clear/copy for the sky band. In the sky, only the columns sprites
; touched need clearing and copying; these run a column range [L,R) (in
; words) over a block of rows by entering an unrolled STZ/TSB chain at
; word L, with an RTS patched in at word R for the duration of the call.
; In: A = first row, Y = row count, _spL/_spR = first/end word (0-64)
; =====================================================================
; MarkGrp — widen the column span of the 8-row groups that rows
; [A, A+Y) touch to include [_mgL, _mgR). Keeps nothing (A/X/Y clobbered).
MarkGrp     cpy    #0
            beq    :mgRts
            cmp    #200
            bcs    :mgRts
            sta    _mgTop
            tya
            clc
            adc    _mgTop
            dec                      ; last row
            cmp    #200
            bcc    :mgLast
            lda    #199
:mgLast     lsr
            lsr
            lsr
            asl
            sta    _mgEnd            ; last group * 2
            lda    _mgTop
            lsr
            lsr
            lsr
            asl
            tax
:mgLoop     lda    _mgL
            cmp    GrpL,x
            bcs    :mgL
            sta    GrpL,x
:mgL        lda    _mgR
            cmp    GrpR,x
            bcc    :mgR
            sta    GrpR,x
:mgR        cpx    _mgEnd
            bcs    :mgRts
            inx
            inx
            bra    :mgLoop
:mgRts      rts

; CopyLower — copy rows _bandEnd-199 (mountains, ground) to the display.
; When the camera, horizon and backdrop are as last frame, the mountains
; and checkerboard drawn this frame are identical to what the display
; already shows, so only the columns sprites, text or the FPS readout
; covered this frame or last need copying, per 8-row group. Otherwise
; every row is copied.
CopyLower   lda    GndValid
            beq    :clFull
            lda    Coordonnee_X
            cmp    LastCamX
            bne    :clFull
            lda    Ligne_Damier
            cmp    LastLigne
            bne    :clFull
            lda    BackdropOfs
            cmp    LastBdOfs
            bne    :clFull
            lda    _bandEnd
            sta    _clRow
:clGrp      lda    _clRow
            cmp    #200
            bcs    :clSave
            lsr
            lsr
            lsr
            asl
            tax                      ; X = group * 2
            asl
            asl
            clc
            adc    #8                ; group's end row
            cmp    #200
            bcc    :clEnd
            lda    #200
:clEnd      sta    _clEnd
            lda    GrpL,x            ; union with last frame's span
            cmp    LastGrpL,x
            bcc    :clL
            lda    LastGrpL,x
:clL        lsr
            sta    _spL
            lda    GrpR,x
            cmp    LastGrpR,x
            bcs    :clR
            lda    LastGrpR,x
:clR        inc
            lsr
            sta    _spR
            lda    _clEnd
            sec
            sbc    _clRow
            tay
            lda    _clRow
            jsr    TSBSpan
            lda    _clEnd
            sta    _clRow
            bra    :clGrp
:clFull     lda    _bandEnd
            jsr    TSBRows
            lda    #1
            sta    GndValid
:clSave     lda    Coordonnee_X
            sta    LastCamX
            lda    Ligne_Damier
            sta    LastLigne
            lda    BackdropOfs
            sta    LastBdOfs
            ldx    #GRP_N*2-2
:clCopy     lda    GrpL,x
            sta    LastGrpL,x
            lda    GrpR,x
            sta    LastGrpR,x
            dex
            dex
            bpl    :clCopy
            rts

; SkyBand — clear (X = 1) or copy to the display (X = 0) the sky band,
; rows [A, _bandEnd), where only sprite, text and FPS columns change.
; One 8-row group at a time, on the columns drawn there: last frame's
; (GrpL/GrpR still hold them when clearing, LastGrpL/LastGrpR when
; copying) and, when copying, this frame's too. One sprite high on the
; left and the Harrier on the right no longer make the whole band full
; width. Until the display holds a full frame (GndValid = 0: level start)
; it uses one span for the band, SkyL/SkyR and LastSkyL/LastSkyR.
SkyBand     sta    _sbRow
            stx    _sbClr
            lda    GndValid
            bne    :sbGrp
            lda    _bandEnd           ; one span
            sec
            sbc    _sbRow
            tay
            lda    LastSkyL
            ldx    _sbClr
            bne    :sbL
            cmp    SkyL
            bcc    :sbL
            lda    SkyL
:sbL        lsr
            sta    _spL
            lda    LastSkyR
            ldx    _sbClr
            bne    :sbR
            cmp    SkyR
            bcs    :sbR
            lda    SkyR
:sbR        inc
            lsr
            sta    _spR
            lda    _sbRow
            ldx    _sbClr
            beq    :sbTsb1
            jmp    ClearSpan
:sbTsb1     jmp    TSBSpan

:sbGrp      lda    _sbRow
            cmp    _bandEnd
            bcs    :sbRts
            lsr
            lsr
            lsr
            asl
            tax                       ; X = group * 2
            asl
            asl
            clc
            adc    #8                 ; group's end row
            cmp    _bandEnd
            bcc    :sbEnd
            lda    _bandEnd
:sbEnd      sta    _sbNext
            lda    _sbClr
            beq    :sbCopy
            lda    GrpL,x             ; clear: last frame's columns
            lsr
            sta    _spL
            lda    GrpR,x
            inc
            lsr
            sta    _spR
            lda    _sbNext
            sec
            sbc    _sbRow
            tay
            lda    _sbRow
            jsr    ClearSpan
            bra    :sbNx
:sbCopy     lda    GrpL,x             ; copy: this frame's and last's
            cmp    LastGrpL,x
            bcc    :sbCL
            lda    LastGrpL,x
:sbCL       lsr
            sta    _spL
            lda    GrpR,x
            cmp    LastGrpR,x
            bcs    :sbCR
            lda    LastGrpR,x
:sbCR       inc
            lsr
            sta    _spR
            lda    _sbNext
            sec
            sbc    _sbRow
            tay
            lda    _sbRow
            jsr    TSBSpan
:sbNx       lda    _sbNext
            sta    _sbRow
            bra    :sbGrp
:sbRts      rts

_sbRow      ds     2
_sbNext     ds     2
_sbClr      ds     2

ClearSpan
            ldx    #StzChain
            bra    SpanRun
TSBSpan
            ldx    #TsbChain
SpanRun
            stx    _spChain
            cpy    #0
            BEQL   :srRts
            sta    _spTmp
            lda    _spL
            cmp    _spR
            BCSL   :srRts            ; empty span
            lda    _spTmp
            asl
            tax
            lda    TBA,x
            sta    _spRow            ; shadow address of first row
            sty    _spCount
            ; entry point: chain + 2*L
            lda    _spL
            asl
            clc
            adc    _spChain
            sta    _spJsr+1
            ; patch an RTS at chain + 2*R (restored below)
            lda    _spR
            asl
            clc
            adc    _spChain
            sta    _spEnd
            tax
            sep    #$20
            lda    |0,x
            sta    _spSave
            lda    #$60              ; RTS
            sta    |0,x
            rep    #$20
            ldal   $E1C068
            ora    #$30              ; enable RAMRD+RAMWRT
            stal   $E1C068
            ldx    _spCount
:srRow      lda    _spRow
            tcd                      ; DP = this row
            lda    #0                ; TSB chain needs A = 0
_spJsr      jsr    StzChain          ; operand patched above
            lda    _spRow
            clc
            adc    #$A0
            sta    _spRow
            dex
            bne    :srRow
            lda    #0
            tcd
            ldal   $E1C068
            and    #$FFCF            ; disable RAMRD+RAMWRT
            stal   $E1C068
            ldx    _spEnd
            sep    #$20
            lda    _spSave
            sta    |0,x              ; restore the patched byte
            rep    #$20
:srRts      rts

StzChain
            stz    $00
            stz    $02
            stz    $04
            stz    $06
            stz    $08
            stz    $0A
            stz    $0C
            stz    $0E
            stz    $10
            stz    $12
            stz    $14
            stz    $16
            stz    $18
            stz    $1A
            stz    $1C
            stz    $1E
            stz    $20
            stz    $22
            stz    $24
            stz    $26
            stz    $28
            stz    $2A
            stz    $2C
            stz    $2E
            stz    $30
            stz    $32
            stz    $34
            stz    $36
            stz    $38
            stz    $3A
            stz    $3C
            stz    $3E
            stz    $40
            stz    $42
            stz    $44
            stz    $46
            stz    $48
            stz    $4A
            stz    $4C
            stz    $4E
            stz    $50
            stz    $52
            stz    $54
            stz    $56
            stz    $58
            stz    $5A
            stz    $5C
            stz    $5E
            stz    $60
            stz    $62
            stz    $64
            stz    $66
            stz    $68
            stz    $6A
            stz    $6C
            stz    $6E
            stz    $70
            stz    $72
            stz    $74
            stz    $76
            stz    $78
            stz    $7A
            stz    $7C
            stz    $7E
            rts
TsbChain
            tsb    $00
            tsb    $02
            tsb    $04
            tsb    $06
            tsb    $08
            tsb    $0A
            tsb    $0C
            tsb    $0E
            tsb    $10
            tsb    $12
            tsb    $14
            tsb    $16
            tsb    $18
            tsb    $1A
            tsb    $1C
            tsb    $1E
            tsb    $20
            tsb    $22
            tsb    $24
            tsb    $26
            tsb    $28
            tsb    $2A
            tsb    $2C
            tsb    $2E
            tsb    $30
            tsb    $32
            tsb    $34
            tsb    $36
            tsb    $38
            tsb    $3A
            tsb    $3C
            tsb    $3E
            tsb    $40
            tsb    $42
            tsb    $44
            tsb    $46
            tsb    $48
            tsb    $4A
            tsb    $4C
            tsb    $4E
            tsb    $50
            tsb    $52
            tsb    $54
            tsb    $56
            tsb    $58
            tsb    $5A
            tsb    $5C
            tsb    $5E
            tsb    $60
            tsb    $62
            tsb    $64
            tsb    $66
            tsb    $68
            tsb    $6A
            tsb    $6C
            tsb    $6E
            tsb    $70
            tsb    $72
            tsb    $74
            tsb    $76
            tsb    $78
            tsb    $7A
            tsb    $7C
            tsb    $7E
            rts

_spChain    ds     2
_spTmp      ds     2
_spRow      ds     2
_spCount    ds     2
_spEnd      ds     2
_spSave     ds     2
_spL        ds     2
_spR        ds     2

; =====================================================================
; UpdateHorizon — map Harrier's Y position to horizon row (Ligne_Damier)
;
; FTA uses Ligne_Damier 137-153 (Table_Lgn). We use 137-139.
; At 137, ground = rows 137-196 (only 3 rows uncovered at bottom).
; At 139, ground = rows 139-198 (1 row uncovered).
; HarrierRow 0-183, /64 → 0-2, +137 = 137-139.
; =====================================================================
UpdateHorizon
            lda    HarrierRow
            lsr
            lsr
            lsr
            lsr
            lsr
            lsr                       ; /64 → 0..2
            clc
            adc    #137
            cmp    #140
            bcc    :ok
            lda    #139
:ok         sta    Ligne_Damier
            rts

; =====================================================================
; SetupSkySCB — assign sky gradient palettes per row (per-frame)
; Reads Table_Ciel from horizon upward to row 0.
; =====================================================================
SetupSkySCB
            sep    #$20
            ldx    Ligne_Damier       ; start at horizon
            ldy    #0
:skyloop    lda    Table_Ciel,y
            stal   SHR_SCB,x
            dex
            bmi    :skyDone           ; went past row 0
            iny
            bra    :skyloop
:skyDone    rep    #$20
            rts

; =====================================================================
; SetupDamierSCB — perspective-correct palette banding for checkerboard
; Ported from FTA's SPACE.S: thick bands at bottom, thin at horizon
; Uses palettes 0 and 1 alternating. Coordonnee_Y = vertical scroll.
; =====================================================================
SetupDamierSCB
            sep    #$30               ; 8-bit A and X/Y
            lda    Coordonnee_Y
            cmp    #15
            bcs    :range2

            ; Range 1: Coordonnee_Y < 15
            ldx    #0                 ; start palette = 0
            lda    Ligne_Damier
            clc
            adc    #$3C              ; + 60 = bottom of ground
            sec
            sbc    Coordonnee_Y
            bra    :flipchk

:range2     ldx    #1                 ; start palette = 1
            lda    Ligne_Damier
            clc
            adc    #$3C+15
            sec
            sbc    Coordonnee_Y

            ; Flip palette assignment every 8 scroll steps (FTA's Select_X)
:flipchk    pha
            lda    Coordonnee_X
            and    #$08
            beq    :noFlip
            txa
            eor    #1
            tax
:noFlip     pla

:updown     sta    _PNT1
            stx    _PNT2
            cmp    #$C5
            bcs    :cycle2

            ; Fill from PNT1 to $C4 with current palette
            lda    _PNT2
            ldx    _PNT1
:fill1      stal   SHR_SCB,x
            inx
            cpx    #$C5
            bcc    :fill1

:cycle2     lda    _PNT2
            eor    #1
            sta    _PNT2

            ; Compute band width: (distance_from_horizon/2 + 1) / 2
            lda    _PNT1
            sec
            sbc    Ligne_Damier
            lsr
            inc
            lsr
            cmp    #2
            bcc    :final

            ; new_start = PNT1 - band_width
            sec
            sbc    _PNT1
            eor    #$FF
            inc
            tay                       ; Y = new start row
            tax                       ; X = new start row
            lda    _PNT2
:fill2      stal   SHR_SCB,x
            inx
            cpx    #$C5
            bcs    :finpal
            cpx    _PNT1
            bcc    :fill2
:finpal     sty    _PNT1
            bra    :cycle2

            ; Near horizon: single-scanline alternation
:final      ldx    _PNT1
:finloop    dex
            cpx    Ligne_Damier
            bcc    :done
            lda    _PNT2
            stal   SHR_SCB,x
            and    #%1
            eor    #1
            sta    _PNT2
            bra    :finloop

:done       rep    #$30
            rts

_PNT1       ds     1
_PNT2       ds     1
Coordonnee_Y da    0

; =====================================================================
; HandleInput — read mouse + check ESC key
; =====================================================================
; Mouse sets HarrierCol/HarrierRow directly (analog position).
; ESC key still quits.
; =====================================================================
CheckESC
            stz    QuitFlag
            sep    #$20
            ldal   KBD_DATA
            bpl    :ceNone
            and    #$7F
            stal   KBD_STROBE
            cmp    #$1B
            bne    :ceNone
            rep    #$20
            lda    #1
            sta    QuitFlag
            rts
:ceNone     rep    #$20
            rts

HandleInput
            stz    QuitFlag
            jsr    READ_MOUSE

            ; Check keys (all 8-bit compares before any REP #$20)
            sep    #$20
            ldal   KBD_DATA
            bpl    :noKey
            and    #$7F
            stal   KBD_STROBE
            cmp    #$1B              ; ESC
            beq    :doEsc
            cmp    #$20              ; spacebar
            beq    :doFire
            cmp    #'N'              ; 'N' = next stage
            beq    :nextStg
            cmp    #'n'
            beq    :nextStg
            cmp    #'I'              ; 'I' = toggle invincibility
            beq    :togInv
            cmp    #'i'
            beq    :togInv
            cmp    #'F'              ; 'F' = toggle FPS readout
            beq    :togFps
            cmp    #'f'
            beq    :togFps
            bra    :noKey
:togFps     rep    #$20
            lda    ShowFPS
            eor    #1
            sta    ShowFPS
            bra    :noKey
:togInv     rep    #$20
            lda    Invincible
            eor    #1
            sta    Invincible
            bra    :noKey
:doFire     rep    #$20
            lda    #1
            sta    FireFlag
            bra    :noKey
:nextStg    rep    #$20
            lda    CurrentStage
            inc
            cmp    #NUM_STAGES
            bcc    :stgOk
            lda    #0
:stgOk      sta    CurrentStage
            jsr    ApplyStageTheme
            bra    :noKey
:doEsc      rep    #$20
            lda    #1
            sta    QuitFlag
            rts
:noKey      rep    #$20
            rts

; =====================================================================
; Mouse driver — ADB mouse via softswitches (from FTA's MOUSE2.S)
; Reads delta X/Y from $E1C024, accumulates into HarrierCol/HarrierRow.
; =====================================================================
Status_Reg  equ   $E1C027
Mouse_Data  equ   $E1C024

Mouse_Xmin  equ   0
Mouse_Xmax  equ   116               ; keep sprite within play area (16px wide)
Mouse_Ymin  equ   0
Mouse_Ymax  equ   148               ; keep sprite above bottom of play area

INIT_MOUSE
            rep    #$30
            lda    #60
            sta    HarrierCol
            lda    #140
            sta    HarrierRow
            jsr    READ_MOUSE        ; flush any pending data
            rep    #$30
            lda    #60
            sta    HarrierCol
            lda    #140
            sta    HarrierRow
            rts

READ_MOUSE
            sep    #$30              ; 8-bit A, X, Y
            ldal   Status_Reg
            bpl    :noData           ; bit 7=0: no data available
            and    #%00000010        ; bit 1: Y data (0=X data ready)
            beq    :xReady
            ldal   Mouse_Data        ; discard Y-only read
:noData     rep    #$30              ; return in 16-bit mode
            rts

:xReady     ldal   Mouse_Data        ; 8-bit: read delta X (7-bit + sign in bit 6)
            sta    MouseTmp          ; save raw byte
            rep    #$30              ; 16-bit for accumulation
            lda    MouseTmp          ; load into 16-bit A (high byte=0)
            and    #$007F            ; mask to 7 bits
            bit    #$0040            ; test sign (bit 6)
            beq    :addX
            ora    #$FF80            ; sign-extend negative
:addX       clc
            adc    HarrierCol
            sta    HarrierCol

            sep    #$30              ; 8-bit for Y delta read
            ldal   Mouse_Data        ; read delta Y + button in bit 7
            sta    MouseTmp          ; save raw byte
            and    #$80              ; isolate button bit (0=pressed)
            bne    :noBtn            ; bit 7 set = NOT pressed
            rep    #$30
            lda    #1
            sta    FireFlag
            bra    :gotBtn
:noBtn      rep    #$30
:gotBtn     lda    MouseTmp
            and    #$007F            ; mask to 7 bits (strip button)
            bit    #$0040            ; test sign (bit 6)
            beq    :addY
            ora    #$FF80            ; sign-extend negative
:addY       clc
            adc    HarrierRow
            sta    HarrierRow

            ; Clamp X to 0..Mouse_Xmax-1
            lda    HarrierCol
            bmi    :clampXmin
            cmp    #Mouse_Xmax
            bcc    :xOk
            lda    #Mouse_Xmax-1
            sta    HarrierCol
            bra    :xOk
:clampXmin  lda    #Mouse_Xmin
            sta    HarrierCol
:xOk
            ; Clamp Y to 0..Mouse_Ymax-1
            lda    HarrierRow
            bmi    :clampYmin
            cmp    #Mouse_Ymax
            bcc    :yOk
            lda    #Mouse_Ymax-1
            sta    HarrierRow
            bra    :yOk
:clampYmin  lda    #Mouse_Ymin
            sta    HarrierRow
:yOk
            rts

MouseTmp    ds    2                  ; temp for sign-extension
FireFlag    ds    2                  ; 1 = fire requested (spacebar)
Invincible  da    0                  ; 1 = invincible (toggle with 'I')

; =====================================================================
; Object System Constants
; =====================================================================
OBJ_SIZE     equ  8          ; bytes per object slot
MAX_OBJECTS  equ  28         ; 8 scenery + 8 enemy + 4 player bullet + 8 enemy bullet
; Object field offsets within each slot
S_Coor_Hori  equ  0          ; horizontal world coordinate (16-bit)
S_Profondeur equ  2          ; depth 0-15, $FFFF=inactive
S_Nature     equ  4          ; 0=tree, 1=pierre, 2=buisson, $83=ship
S_Altitude   equ  6          ; vertical altitude (0=ground)

SCENERY_END   equ  8          ; slots 0-7: scenery (tree/rock/bush)
ENEMY_START   equ  8          ; slots 8-15: enemies (ship/trident/boss segments)
BULLET_START  equ  16         ; slots 16-19: player bullets
EBULLET_START equ  20         ; slots 20-27: enemy bullets
BULLET_NATURE equ  $81        ; FTA's bullet nature code
EXPLO_NATURE  equ  $82        ; explosion (dying enemy)
SHIP_NATURE   equ  $83        ; FTA's ship nature code
ROBOT_NATURE  equ  $84        ; walking robot enemy
TRIDENT_NATURE equ  $85       ; spinning trident enemy
EBULLET_NATURE equ  $86       ; enemy bullet (animated TirAnim)
DRAGON_HEAD   equ  $87        ; dragon head (hittable boss segment)
DRAGON_BODY   equ  $88        ; dragon body segment — Mid sprites (approaching)
DRAGON_BODY_B equ  $89        ; dragon body segment — Back sprites (retreating)
ESLOT3_NATURE equ  $8A        ; enemy slot 3 (slots 0-2 are $83-$85)

; Enemy sprite slots (docs/sprites.md): each level loads up to 4 enemy
; types from .SPR files and builds them at level start
ESLOT_COUNT   equ  4
ESLOT_BASE    equ  320        ; shape numbers 320-447, 32 per slot
ESLOT_FRAMES  equ  32
SSLOT_FRAMES  equ  16
SSLOT_BASE    equ  256        ; scenery slots: shape numbers 256-319, 16 per slot
SSLOT3_NATURE equ  $8B        ; scenery slot 3 (slots 0-2 are natures 0-2)
NUM_SHAPES    equ  448        ; TABLE_ROUT entries / Shape_Largeur / Shape_Hauteur
FACE_BASE     equ  156        ; dragon and enemy-bullet shapes follow
MID_BASE      equ  172
BACK_BASE     equ  187
FIRE_BASE     equ  203
SPR_BUF       equ  $510000    ; 4 x 16 KB: the slots' .SPR files (enemy sets, then
                              ; scenery sets: only needed while a slot is built)
SPR_SLOT_SIZE equ  $4000
ESET_MAX      equ  64         ; set table: count + paths, padded with zeros

; Object behaviour flags (ObjFlags table) — see docs/level-format.md
OF_SOLID    equ  $01           ; kills the player on contact
OF_SHOOT    equ  $02           ; player bullets can hit it
OF_TALL     equ  $04           ; bullet hits ignore altitude
                               ; ($08 was OF_LOWHIT; box overlap replaced it)
OF_FLY      equ  $10           ; flying: altitude scale floor of 12
OF_INDESTR  equ  $20           ; scenery: indestructible wherever it spawns

; Harrier collision hitbox, relative to the sprite's top-left
; (sprite is 16 bytes x 48 rows; the hitbox is the body)
HIT_X0      equ  4             ; bytes
HIT_X1      equ  12            ; bytes (exclusive)
HIT_Y0      equ  6             ; rows
HIT_Y1      equ  46            ; rows (exclusive)

; Level file (docs/level-format.md)
LEVEL_BASE  equ  $438000       ; bank $43, after the sidebar; max 32 KB
LEVEL_MAGIC1 equ $4853         ; 'SH' (little-endian word)
LEVEL_MAGIC2 equ $564C         ; 'LV'
LEVEL_VERSION equ 1
LOP_END     equ  0
LOP_SPEED   equ  1
LOP_AMBIENT equ  2
LOP_PLACE   equ  3
LOP_THEME   equ  4
LOP_LOOP    equ  5
LOP_WAVE    equ  6
LOP_FORMATION equ 7
LOP_BOSS    equ  8
LOP_WAITBOSS equ 9          ; hold the event list here while a boss is alive
LOP_TEXT    equ  10         ; show a message (LevelText)
LOP_BACKDROP equ 11         ; switch the backdrop band (docs/backdrops.md)
LOP_MUSIC   equ  12         ; switch songs (docs/music.md)
; Backdrops: FTA's mountains at $400000 (0), the level's at $402000.. (1-6),
; 8 KB apart in bank $40 (the font is at $40F000). MOUNT layout, 7 KB each.
BD_BASE     equ  $400000
BD_STRIDE   equ  $2000
BD_MAX      equ  6
BD_SIZE     equ  $1C00
RESERVED_DEPTH equ $FFFE       ; enemy slot reserved by a wave, not yet visible
SPEED_MIN   equ  1
SPEED_MAX   equ  48            ; ground step = speed/2 must stay < 30
DEFAULT_SPEED equ 16           ; Z units/frame = 1 depth step per frame
AMB_RESERVE equ  2             ; free scenery slots ambient leaves for PLACE
AMB_MAX     equ  8             ; max ambient mix entries
BULLET_SI   equ  3*6           ; ShapeInfo offset of the player bullet type

; Legacy demo level script opcodes
CMD_WAVE    equ  1             ; spawn enemy wave formation
CMD_BOSS    equ  2             ; spawn boss fight
CMD_SCENERY equ  3             ; spawn scripted scenery obstacle
CMD_END     equ  $FF           ; end of script

; =====================================================================
; InitObjects — mark all object slots inactive
; =====================================================================
InitObjects
            ldx    #0
:loop       lda    #$FFFF           ; reload each pass: txa below clobbers A
            sta    ObjArray+S_Profondeur,x
            txa
            clc
            adc    #OBJ_SIZE
            tax
            cpx    #MAX_OBJECTS*OBJ_SIZE
            bcc    :loop
            ; Clear path state for enemy slots
            ldx    #0
            lda    #0
:clrPath    sta    PathPtr,x
            sta    PathFrame,x
            sta    LingerTimer,x
            sta    EnPath,x
            sta    EnDelay,x
            inx
            inx
            cpx    #NUM_ENEMY_SLOTS*2
            bcc    :clrPath
            ; Clear enemy bullet velocity arrays
            ldx    #0
:clrEB      sta    EBulletDAlt,x
            sta    EBulletTimer,x
            sta    EBulletScrX,x
            sta    EBulletScrDX,x
            inx
            inx
            cpx    #NUM_EBULLET_SLOTS*2
            bcc    :clrEB
            stz    BossActive
            stz    RespawnTimer
            stz    GameFrame
            stz    ScriptActive
            stz    SlotLocked
            stz    SlotIndestr
            DO     DEMO_MODE
            ; Init level script
            lda    #2               ; skip 2-byte header
            sta    ScriptIdx
            lda    #1
            sta    ScriptActive
            lda    #Level1Script
            sta    ScriptPtr
            FIN                     ; DEMO_MODE
            jsr    InitLevel        ; scenery now comes from the level file
            jsr    StartMusic       ; the song starts with the level
            lda    #SFX_READY
            jsr    PlaySfx
            rts

; =====================================================================
; Shape_Action — move objects closer each frame, spawn new ones
; =====================================================================
Shape_Action
            rep    #$30
            stz    _ambFree
            ldx    #0
:saLoop     lda    ObjArray+S_Profondeur,x
            bmi    :saFree         ; $FFFF = inactive → count as free
            ; Check if this is an explosion (scenery got shot)
            lda    ObjArray+S_Nature,x
            and    #$00FF
            cmp    #EXPLO_NATURE
            bne    :saMove
            ; Explosion countdown
            lda    ObjArray+S_Altitude,x
            dec
            sta    ObjArray+S_Altitude,x
            BNEL   :saNext         ; still animating
            lda    #$FFFF          ; done → deactivate
            sta    ObjArray+S_Profondeur,x
            jsr    ClearSlotFlags
            brl    :saNext
:saMove     ; Active: move closer by ScrollSpeed Z units (1/16 depth step)
            lda    ObjZ,x
            sec
            sbc    ScrollSpeed
            bmi    :saGone          ; passed the player
            sta    ObjZ,x
            lsr
            lsr
            lsr
            lsr                     ; depth = Z >> 4
            sta    ObjArray+S_Profondeur,x
            brl    :saNext
:saGone     jsr    ClearSlotFlags
            lda    #$FFFF           ; deactivate
            sta    ObjArray+S_Profondeur,x
            brl    :saNext

:saFree     inc    _ambFree

:saNext     txa
            clc
            adc    #OBJ_SIZE
            tax
            cpx    #SCENERY_END*OBJ_SIZE
            BCCL   :saLoop

            ; Spawn after moving, so new objects first appear at the horizon
            jsr    RunLevel         ; advance distance, fire level events
            jsr    AmbientSpawn     ; level-driven random scenery

            ; The enemy loop starts at the first enemy slot. (It used to rely
            ; on X left over from the scenery loop; the calls above clobber X.)
            ldx    #ENEMY_START*OBJ_SIZE

            ; --- Enemy slots (8-15): move active enemies every frame ---
            ; Wave enemies (EnPath set) follow level paths; others below.
:enLoop     txa
            sec
            sbc    #ENEMY_START*OBJ_SIZE
            lsr
            lsr                     ; word index into the En* arrays
            tay
            lda    EnPath,y
            beq    :enOld
            stx    _Exploreur
            jsr    WaveEnemy
            ldx    _Exploreur
            brl    :enNext
:enOld      lda    ObjArray+S_Profondeur,x
            BMIL   :enNext         ; inactive → skip
            lda    ObjArray+S_Nature,x
            and    #$00FF          ; mask off speed in high byte
            cmp    #EXPLO_NATURE
            BEQL   :enExplo

            ; --- Check for path-based movement ---
            stx    _Exploreur       ; save ObjArray index
            txa
            sec
            sbc    #ENEMY_START*OBJ_SIZE  ; slot-relative offset
            lsr                     ; /4 → word index into PathPtr
            lsr
            tay
            lda    PathPtr,y
            beq    :enLegacy        ; 0 = use old depth-indexed curves
            brl    :enPath          ; non-zero = path-based movement

            ; --- Legacy depth-indexed movement ---
:enLegacy   ldx    _Exploreur       ; restore ObjArray index
            lda    ObjArray+S_Nature,x
            and    #$00FF
            cmp    #SHIP_NATURE
            beq    :enMove
            cmp    #TRIDENT_NATURE
            beq    :enMove
            cmp    #ROBOT_NATURE
            BNEL   :enNext

            ; --- Check if lingering at depth 0 ---
:enMove     stx    _tempAlt
            txa
            sec
            sbc    #ENEMY_START*OBJ_SIZE
            lsr
            lsr                     ; /4 → slot word index
            tay
            ldx    _tempAlt
            lda    LingerTimer,y
            beq    :enNoLinger      ; 0 = not lingering, do normal movement
            ; Lingering: count down, deactivate when done
            dec
            sta    LingerTimer,y
            bne    :enStayD0
            ; Timer expired → deactivate
            lda    #$FFFF
            sta    ObjArray+S_Profondeur,x
            brl    :enNext
:enStayD0   brl    :enNext          ; stay at depth 0, animation handles display

            ; --- Normal movement ---
:enNoLinger
            ; Robots walk straight — skip drift and altitude curve
            lda    ObjArray+S_Nature,x
            and    #$00FF
            cmp    #ROBOT_NATURE
            beq    :enAdvance
            ; Apply horizontal drift from ShipXCurve (ships only)
            lda    ObjArray+S_Profondeur,x
            tay
            lda    ShipXCurve,y
            and    #$00FF           ; curve velocity (unsigned magnitude)
            sta    _tempAlt
            lda    ObjArray+S_Altitude,x
            and    #$FF00           ; high byte = direction ($FF=left, $01=right)
            beq    :enNoDrift
            bmi    :enDriftNeg
            ; Positive direction: add curve value
            lda    ObjArray+S_Coor_Hori,x
            clc
            adc    _tempAlt
            sta    ObjArray+S_Coor_Hori,x
            bra    :enNoDrift
:enDriftNeg ; Negative direction: subtract curve value
            lda    ObjArray+S_Coor_Hori,x
            sec
            sbc    _tempAlt
            sta    ObjArray+S_Coor_Hori,x
:enNoDrift
:enAdvance
            ; Advance depth: decrement by speed (high byte of S_Nature)
            lda    ObjArray+S_Nature,x
            xba
            and    #$00FF           ; speed = depth steps per frame
            sta    _tempAlt
            lda    ObjArray+S_Profondeur,x
            sec
            sbc    _tempAlt         ; depth -= speed
            bmi    :enDeact
            bne    :enAlive
            ; Depth just hit 0 — compute linger from ShapeInfo
            sta    ObjArray+S_Profondeur,x  ; store 0
            ; 1) Look up ShapeInfo index for this nature
            lda    ObjArray+S_Nature,x
            and    #$00FF
            cmp    #$80
            bcc    :enDeact         ; scenery natures → deactivate
            sec
            sbc    #$81-3           ; $81→3, $82→4, etc.
            asl
            sta    _siIdx
            asl
            clc
            adc    _siIdx           ; ×6 = ShapeInfo offset
            tay
            ; 2) Check numAnim
            lda    ShapeInfo+2,y    ; high byte = numAnim
            and    #$FF00
            beq    :enDeact         ; numAnim=0 → deactivate
            ; 3) Linger = 2 × PINGPONG_LEN × (1<<speed)
            lda    ShapeInfo+4,y    ; animSpeed
            and    #$00FF
            tay                     ; Y = shift count
            lda    #PINGPONG_LEN*2  ; 2 full ping-pong cycles
:enShift    dey
            bmi    :enShifted
            asl                     ; ×2 per speed level
            bra    :enShift
:enShifted  sta    _siTemp          ; linger frame count
            ; 4) Compute slot index and store linger
            stx    _siIdx
            txa
            sec
            sbc    #ENEMY_START*OBJ_SIZE
            lsr
            lsr                     ; /4 → word index
            tay
            lda    _siTemp
            sta    LingerTimer,y
            ldx    _siIdx
            brl    :enNext
:enDeact    lda    #$FFFF          ; passed player → deactivate
            sta    ObjArray+S_Profondeur,x
            brl    :enNext
:enAlive    sta    ObjArray+S_Profondeur,x
            ; Update altitude from curve table
            tay
            lda    ShipAltCurve,y
            and    #$00FF
            sta    _tempAlt
            lda    ObjArray+S_Altitude,x
            and    #$FF00
            ora    _tempAlt
            sta    ObjArray+S_Altitude,x

            brl    :enNext

            ; =============================================================
            ; Path-based movement: read (dHori, dDepth, altitude) per frame
            ; Path format: byte 0 = numFrames, then 3 bytes per frame
            ;   byte 0: dHori (signed, applied to S_Coor_Hori)
            ;   byte 1: dDepth (signed, applied to S_Profondeur)
            ;   byte 2: altitude (unsigned, written to low byte of S_Altitude)
            ; =============================================================
:enPath     sta    _pathPtr         ; save path table address
            sty    _pathSlot        ; save slot index (word offset)
            lda    PathFrame,y
            sta    _pathFrame       ; current frame

            ; Compute data offset: pathBase + 2 + frame*3
            ; (byte 0 = numFrames, byte 1 = loopFrame, data starts at byte 2)
            lda    _pathFrame
            asl                     ; *2
            clc
            adc    _pathFrame       ; *3
            clc
            adc    #2               ; +2 (skip header)
            clc
            adc    _pathPtr         ; + path base address
            sta    _pathDataOfs     ; Y-index for absolute,Y reads

            ldx    _Exploreur       ; restore ObjArray index

            ; --- Read dHori (signed byte) and apply ---
            ldy    _pathDataOfs
            lda    |0,y             ; 16-bit read: [dDepth:dHori]
            and    #$00FF           ; isolate dHori
            cmp    #$0080
            bcc    :phPos
            ora    #$FF00           ; sign-extend negative
:phPos      clc
            adc    ObjArray+S_Coor_Hori,x
            sta    ObjArray+S_Coor_Hori,x

            ; --- Read dDepth (signed byte) and apply ---
            ldy    _pathDataOfs
            iny                     ; point to dDepth
            lda    |0,y             ; 16-bit read: [altitude:dDepth]
            and    #$00FF           ; isolate dDepth
            cmp    #$0080
            bcc    :pdPos
            ora    #$FF00           ; sign-extend negative
:pdPos      clc
            adc    ObjArray+S_Profondeur,x
            cmp    #$0010           ; depth > 15?
            bcc    :pdOk
            cmp    #$8000           ; negative (passed player)?
            bcs    :pdKill
            lda    #$000F           ; clamp to 15
            bra    :pdOk
:pdKill     lda    #$FFFF           ; past player → deactivate
            sta    ObjArray+S_Profondeur,x
            ldy    _pathSlot
            lda    #0
            sta    PathPtr,y
            sta    PathFrame,y
            brl    :enNext
:pdOk       sta    ObjArray+S_Profondeur,x

            ; --- Read altitude (unsigned byte) and store ---
            ldy    _pathDataOfs
            iny
            iny                     ; point to altitude
            lda    |0,y             ; 16-bit read
            and    #$00FF           ; isolate altitude
            sta    ObjArray+S_Altitude,x

            ; --- Advance frame counter, check if done ---
            ldy    _pathSlot
            lda    PathFrame,y
            inc
            sta    PathFrame,y
            sta    _pathFrame       ; save new count

            ; --- Check if this frame triggers enemy bullet ---
            jsr    CheckFireFrame

            ; Compare against numFrames (byte 0 of path)
            ldy    _pathPtr
            lda    |0,y             ; read [loopFrame:numFrames]
            and    #$00FF           ; isolate numFrames
            cmp    _pathFrame
            BNEL   :enNext          ; path still running
            ; Path complete — check for loop
            ldy    _pathPtr
            lda    |0,y             ; re-read [loopFrame:numFrames]
            xba                      ; loopFrame → low byte
            and    #$00FF
            cmp    #$FF
            beq    :enPathEnd       ; $FF = no loop → deactivate
            ; Loop: reset PathFrame to loopFrame
            ldy    _pathSlot
            sta    PathFrame,y
            brl    :enNext
:enPathEnd  ; Path complete, no loop → deactivate enemy
            ldx    _Exploreur
            lda    #$FFFF
            sta    ObjArray+S_Profondeur,x
            ldy    _pathSlot
            lda    #0
            sta    PathPtr,y
            sta    PathFrame,y
            brl    :enNext

            ; --- Explosion countdown ---
:enExplo    lda    ObjArray+S_Altitude,x
            dec
            sta    ObjArray+S_Altitude,x
            bne    :enNext         ; still animating
            ; Explosion done — deactivate slot
            lda    #$FFFF
            sta    ObjArray+S_Profondeur,x

:enNext     txa
            clc
            adc    #OBJ_SIZE
            tax
            cpx    #BULLET_START*OBJ_SIZE
            BCCL   :enLoop

            ; --- Boss segment update (ring buffer follow) ---
            jsr    BossUpdate       ; boss body follows the head (level bosses)

            ; --- Level script: spawn waves/bosses/scenery by frame ---
            DO     DEMO_MODE
            jsr    RunScript
            FIN

:wvDone
            ; --- Player bullet slots (12-15): move toward horizon ---
            ldx    #BULLET_START*OBJ_SIZE
:saLoop2    lda    ObjArray+S_Profondeur,x
            bmi    :saNext2        ; inactive
            txa                     ; deflected? glance off sideways and up
            sec
            sbc    #BULLET_START*OBJ_SIZE
            lsr
            lsr
            tay
            lda    PBulDefl,y
            beq    :saMove2
            clc
            adc    ObjArray+S_Coor_Hori,x
            sta    ObjArray+S_Coor_Hori,x
            lda    ObjArray+S_Altitude,x
            and    #$00FF
            clc
            adc    #DEFL_RISE
            cmp    #$100
            bcc    :saAlt2
            lda    #$FFFF           ; flew off the top: gone
            bra    :saStore2
:saAlt2     sta    ObjArray+S_Altitude,x
:saMove2    lda    ObjArray+S_Profondeur,x
            inc                     ; bullet moves away from player
            cmp    #11             ; past max depth?
            bcc    :saStore2
            lda    #$FFFF          ; deactivate
:saStore2   sta    ObjArray+S_Profondeur,x
:saNext2    txa
            clc
            adc    #OBJ_SIZE
            tax
            cpx    #EBULLET_START*OBJ_SIZE
            bcc    :saLoop2

            DO     DEMO_MODE
            jsr    TestEnemyBullet    ; DEBUG: spawn test bullet
            FIN

            ; --- Enemy bullet slots (20-27): timer-based depth ---
EBUL_TICK   equ    4                ; frames between depth decrements (bullet speed:
                                    ; higher = slower; EBulRecip follows it)
            ldx    #EBULLET_START*OBJ_SIZE
            ldy    #0               ; velocity/timer array index
:ebLoop     lda    ObjArray+S_Profondeur,x
            BMIL   :ebNext          ; inactive
            ; Decrement timer; when 0, advance depth
            lda    EBulletTimer,y
            dec
            bpl    :ebNoAdv
            ; Timer expired — decrement depth
            lda    ObjArray+S_Profondeur,x
            dec
            bmi    :ebKill          ; past player → deactivate
            sta    ObjArray+S_Profondeur,x
            lda    #EBUL_TICK-1     ; reset timer
:ebNoAdv    sta    EBulletTimer,y
            ; Apply altitude velocity every frame (smooth descent)
            lda    ObjArray+S_Altitude,x
            and    #$00FF
            clc
            adc    EBulletDAlt,y
            bmi    :ebAltClamp
            cmp    #$100
            bcc    :ebAltOk
:ebAltClamp lda    #0
:ebAltOk    sta    ObjArray+S_Altitude,x
            ; Screen-space horizontal movement (jitter-free)
            ; Accumulate screen offset
            lda    EBulletScrX,y
            clc
            adc    EBulletScrDX,y
            sta    EBulletScrX,y
            ; Convert screen offset to world X:
            ;   worldDelta = screenDelta * 16 / Decalage_Y[depth]
            ;   worldX = Coordonnee_X + worldDelta
            ; Use reciprocal: worldDelta = screenDelta * EBInvDecal[depth] >> 8
            sta    _ebSign          ; save signed screen offset
            Inverse                  ; make positive
            cmp    #$100
            bcc    :ebXClOk
            lda    #$FF
:ebXClOk    sta    _ebAbs           ; |screenX| clamped to 255
            stx    _ebSaveX
            sty    _ebSaveY
            ; Get current depth
            lda    ObjArray+S_Profondeur,x
            and    #$00FF
            tax
            sep    #$30
            lda    EBInvDecal,x     ; reciprocal for this depth
            tay                      ; Y = reciprocal
            lda    _ebAbs           ; A = |screenX|
            jsr    MULTI            ; A×Y → A (16-bit result)
            mx     %00
            lsr
            lsr
            lsr
            lsr
            lsr
            lsr
            lsr
            lsr                      ; >> 8
            ; Apply sign
            ldx    _ebSign
            bpl    :ebXPos
            eor    #$FFFF
            inc
:ebXPos     clc
            adc    Coordonnee_X
            ldx    _ebSaveX
            sta    ObjArray+S_Coor_Hori,x
            ldy    _ebSaveY
            bra    :ebNext
:ebKill     lda    #$FFFF
            sta    ObjArray+S_Profondeur,x
:ebNext     txa
            clc
            adc    #OBJ_SIZE
            tax
            iny
            iny
            cpx    #MAX_OBJECTS*OBJ_SIZE
            BCCL   :ebLoop

            ; --- Bullet-enemy collision detection ---
            jsr    CheckCollisions
            rts

; =====================================================================
; CheckCollisions — test each bullet against each enemy
; Flash border red on hit, deactivate both
; Now checks bullets vs ALL objects (scenery + enemies)
; =====================================================================
CheckCollisions
            rep    #$30
            ldx    #BULLET_START*OBJ_SIZE
:colBullet  lda    ObjArray+S_Profondeur,x
            BMIL   :colNextB       ; bullet inactive
            txa                     ; deflected bullets hit nothing more
            sec
            sbc    #BULLET_START*OBJ_SIZE
            lsr
            lsr
            tay
            lda    PBulDefl,y
            BNEL   :colNextB
            lda    ObjArray+S_Profondeur,x
            sta    _colBDepth
            lda    ObjArray+S_Altitude,x
            and    #$00FF
            sta    _colBAlt        ; bullet altitude

            ldy    #0              ; check ALL object slots (0-11)
:colTarget  cpy    #BULLET_START*OBJ_SIZE
            BCSL   :colNextB       ; past last target slot
            lda    ObjArray+S_Profondeur,y
            BMIL   :colNextT       ; inactive
            ; Skip objects whose type isn't shootable (ObjFlags)
            lda    ObjArray+S_Nature,y
            and    #$00FF
            sta    _colNature
            jsr    NatToIdx2
            phx
            tax
            lda    ObjFlags,x
            plx
            sta    _colFlags
            and    #OF_SHOOT
            BEQL   :colNextT

            ; Check depth match (within ±1)
            lda    ObjArray+S_Profondeur,y
            sec
            sbc    _colBDepth
            bpl    :colDAbs
            eor    #$FFFF
            inc
:colDAbs    cmp    #2
            BCSL   :colNextT

            ; Check horizontal proximity
            lda    ObjArray+S_Coor_Hori,x    ; bullet X
            sec
            sbc    ObjArray+S_Coor_Hori,y    ; target X
            bpl    :colHAbs
            eor    #$FFFF
            inc
:colHAbs    ; Sprite overlap at the target's depth (screen bytes):
            ;   |dx| * Decalage_Y[depth] / 16  <  (targetWidth + bulletWidth) / 2
            ; (was a fixed |dx| < 16 world units: about 3x a tree's width,
            ; so visible misses destroyed things)
            cmp    #$FF
            bcc    :colDxOk
            lda    #$FF
:colDxOk    sta    _colDX
            phx
            phy
            lda    ObjArray+S_Profondeur,y
            sta    _colTD           ; target depth
            tax
            lda    Decalage_Y,x
            and    #$00FF
            tay                     ; Y = perspective scale
            lda    _colDX
            jsr    MULTI            ; A = |dx| * scale (clobbers X)
            lsr
            lsr
            lsr
            lsr                     ; /16 → screen bytes between centres
            sta    _colProj
            ; Target sprite: ShapeInfo base + min(depth, maxDepth-1)
            lda    _colNature
            jsr    NatToIdx2
            sta    _colTmp
            asl
            clc
            adc    _colTmp          ; type index * 6
            tax
            lda    ShapeInfo+2,x
            and    #$00FF
            dec                     ; maxDepth - 1
            cmp    _colTD
            bcc    :colTDepth       ; maxDepth-1 < depth: use maxDepth-1
            lda    _colTD
:colTDepth  sta    _colTmp          ; clamped depth
            lda    ShapeInfo+2,x
            bpl    :colTFrame       ; per-depth poses (numAnim bit 7)?
            xba
            and    #$007F           ; n animated depths
            cmp    _colTmp          ; n <= depth: still frame
            beq    :colTStill
            bcc    :colTStill
            lda    _colTmp          ; depth < n: pose 0 at depth*4
            asl
            asl
            bra    :colTSet
:colTStill  sta    _colTD           ; (target depth no longer needed)
            asl
            clc
            adc    _colTD           ; 3n
            clc
            adc    _colTmp          ; + depth
            bra    :colTSet
:colTFrame  lda    _colTmp
:colTSet    clc
            adc    ShapeInfo,x      ; target shape number
            tax
            lda    Shape_Largeur,x
            and    #$00FF
            sta    _colW
            ; Bullet sprite: bullet type's base + min(bullet depth, maxDepth-1)
            lda    ShapeInfo+BULLET_SI+2
            and    #$00FF
            dec
            cmp    _colBDepth
            bcc    :colBDepthOk
            lda    _colBDepth
:colBDepthOk clc
            adc    ShapeInfo+BULLET_SI
            tax
            lda    Shape_Largeur,x
            and    #$00FF
            clc
            adc    _colW
            lsr                     ; half the summed widths
            ply
            plx
            cmp    _colProj
            BEQL   :colNextT
            BCCL   :colNextT        ; centres too far apart: no overlap

            ; Altitude check (skipped for OF_TALL types, e.g. trees)
            lda    _colFlags
            and    #OF_TALL
            bne    :colHit
            ; Compare bullet altitude vs target altitude
            lda    ObjArray+S_Altitude,y
            and    #$00FF
            sec
            sbc    _colBAlt
            bpl    :colAAbs
            eor    #$FFFF
            inc
:colAAbs    cmp    #$18            ; within 24 altitude units?
            BCSL   :colNextT

:colHit     ; HIT! Indestructible target (the dragon's body, a shielded
            ; enemy, indestructible scenery)?
            phy
            tya
            lsr
            lsr                     ; slot*2 (SlotBitTbl word index)
            tay
            lda    SlotBitTbl,y
            ply
            and    SlotIndestr
            beq    :colKill
            ; Scenery or enemy: the shot glances off, away from the
            ; target's centre, and climbs off screen hitting nothing more
            phx
            phy
            lda    #SFX_DEFLECT
            jsr    PlaySfx
            ply
            plx
            lda    ObjArray+S_Coor_Hori,x
            sec
            sbc    ObjArray+S_Coor_Hori,y
            bmi    :colDefL         ; bullet left of the target's centre
            lda    #DEFL_DX
            bra    :colDefSet
:colDefL    lda    #0-DEFL_DX
:colDefSet  pha
            txa
            sec
            sbc    #BULLET_START*OBJ_SIZE
            lsr
            lsr
            tay
            pla
            sta    PBulDefl,y
            BRL    :colNextB
:colKill    lda    #$FFFF
            sta    ObjArray+S_Profondeur,x   ; kill bullet

            ; Boss head: lose health instead of exploding (BossHit)
            lda    _colNature
            cmp    #DRAGON_HEAD
            bne    :colNormal
            phx
            phy
            jsr    BossHit
            lda    #SFX_HIT
            jsr    PlaySfx
            ply
            plx
            lda    #8
            sta    HitFlashTimer
            bra    :colNextB

:colNormal  ; Convert target to explosion
            phx
            phy
            lda    #SFX_EXPLODE
            jsr    PlaySfx
            ply
            plx
            lda    #EXPLO_NATURE
            sta    ObjArray+S_Nature,y
            lda    #10
            sta    ObjArray+S_Altitude,y     ; explosion timer

            ; Clear path state if this was an enemy slot. X holds the bullet
            ; being processed: keep it (it used to be clobbered here, so the
            ; bullet loop carried on with X = path index and treated the
            ; following enemy slots as bullets, deleting one).
            phx
            tya
            sec
            sbc    #ENEMY_START*OBJ_SIZE
            bmi    :colNoPath       ; not an enemy slot
            lsr
            lsr                      ; /4 → word index
            tax
            lda    #0
            sta    PathPtr,x
            sta    PathFrame,x
            sta    EnPath,x         ; wave enemy: stop following its path
:colNoPath  plx
            lda    #8
            sta    HitFlashTimer
            bra    :colNextB       ; bullet used up, next bullet

:colNextT   tya
            clc
            adc    #OBJ_SIZE
            tay
            brl    :colTarget

:colNextB   txa
            clc
            adc    #OBJ_SIZE
            tax
            cpx    #EBULLET_START*OBJ_SIZE
            BCCL   :colBullet

            ; Player-enemy collision now handled in Print_Shape
            rts

_colBDepth  ds     2
_colBAlt    ds     2
_colNature  ds     2
_colFlags   ds     2
_colDX      ds     2
_colTD      ds     2
_colProj    ds     2
_colTmp     ds     2
_colW       ds     2
HitFlashTimer da   0               ; frames remaining for hit flash
PlayerDead    da   0               ; non-zero = death animation active
DeathTimer    da   0               ; frames remaining in death anim
RespawnTimer  da   0               ; frames of grace left after respawning
RESPAWN_GRACE equ  60              ; 3 s at 20 fps: no hits, Harrier blinks

; =====================================================================
; Tir_Action — spawn bullet when spacebar pressed
; =====================================================================
Tir_Action
            rep    #$30
            lda    FireFlag
            beq    :noFire
            stz    FireFlag

            ; Find a free bullet slot (12-15)
            ldx    #BULLET_START*OBJ_SIZE
:findSlot   lda    ObjArray+S_Profondeur,x
            bmi    :fireOk           ; $FFFF = free
            txa
            clc
            adc    #OBJ_SIZE
            tax
            cpx    #MAX_OBJECTS*OBJ_SIZE
            bcc    :findSlot
:noFire     rts                      ; all slots full or no fire

:fireOk     phx
            lda    #SFX_SHOT
            jsr    PlaySfx
            plx
            stz    ObjArray+S_Profondeur,x ; depth 0 (foreground)
            txa                       ; not deflected (PBulDefl)
            sec
            sbc    #BULLET_START*OBJ_SIZE
            lsr
            lsr
            tay
            lda    #0
            sta    PBulDefl,y
            lda    #BULLET_NATURE
            sta    ObjArray+S_Nature,x
            ; Altitude: pixels above ground, scaled for /32 in Print_Shape
            ; ground_row at depth 0 ≈ Ligne_Damier + 36 (Decalage_Y[0]=56, sprite height ~20)
            ; raw = ground_row - HarrierRow, then *4/7 to compensate *56/32
            lda    Ligne_Damier
            clc
            adc    #36
            sec
            sbc    HarrierRow
            and    #$FF
            ; Approximate *4/7: shift right 1 then subtract shift right 3
            ; *4/7 ≈ 0.571; *1/2 + *1/16 = 0.5625 (close enough)
            pha                       ; save raw
            lsr                       ; raw/2
            sta    ObjArray+S_Altitude,x ; temp
            pla
            lsr
            lsr
            lsr
            lsr                       ; raw/16
            clc
            adc    ObjArray+S_Altitude,x ; raw/2 + raw/16 ≈ raw*9/16
            sta    ObjArray+S_Altitude,x
            ; Horizontal: convert screen delta to world coords
            ; Projection = delta * Decalage_Y[0] / 16 = delta * 56/16 = delta * 3.5
            ; Inverse: world = screen_delta * 16 / 56 ≈ screen_delta * 2/7
            ; Approx 2/7 ≈ 0.286: use (delta/4) + (delta/32) ≈ 0.281
            lda    HarrierCol
            and    #$FF
            clc
            adc    #8                ; Harrier centre (sprite is 16 bytes);
                                     ; sprites are drawn centred on their x
            sec
            sbc    #$40              ; signed screen delta from center
            sta    _tempAlt          ; save signed delta
            cmp    #$8000
            ror                       ; /2
            cmp    #$8000
            ror                       ; /4 (arithmetic)
            sta    ObjArray+S_Coor_Hori,x ; temp
            lda    _tempAlt
            cmp    #$8000
            ror
            cmp    #$8000
            ror
            cmp    #$8000
            ror
            cmp    #$8000
            ror
            cmp    #$8000
            ror                       ; /32 (arithmetic)
            clc
            adc    ObjArray+S_Coor_Hori,x ; /4 + /32 ≈ /3.5
            clc
            adc    Coordonnee_X
            sta    ObjArray+S_Coor_Hori,x
            rts

; =====================================================================
; CheckFireFrame — check if current path frame triggers enemy bullet
; Uses _pathFrame (just-advanced frame), _Exploreur (enemy ObjArray index)
; Currently only ships have fire frames.
; =====================================================================
CheckFireFrame
            rep    #$30
            ldx    _Exploreur
            lda    ObjArray+S_Nature,x
            and    #$00FF
            cmp    #SHIP_NATURE
            bne    :cffDone          ; only ships fire for now
            ; Scan ShipFireFrames for match
            ldy    #0
:cffScan    lda    ShipFireFrames,y
            and    #$00FF
            cmp    #$FF
            beq    :cffDone          ; end of list
            cmp    _pathFrame
            beq    :cffFire
            iny
            bra    :cffScan
:cffFire    jsr    SpawnEnemyBullet
:cffDone    rts

; =====================================================================
; Level system — distance timeline, scenery events, ambient spawning.
; Format: docs/level-format.md. The level file is loaded at LEVEL_BASE
; (bank $43) and read with long-indexed loads: ldal LEVEL_BASE+n,x where
; X = offset of the current event.
; =====================================================================

; InitLevel — validate the loaded level and start it. Without a valid
; file the game runs as a blank slate (no events, no ambient scenery).
InitLevel
            rep    #$30
            ldx    #MSG_MAX*2-2     ; no messages on screen
:ilMsg      stz    MsgTimer,x
            dex
            dex
            bpl    :ilMsg
            stz    EsetOff          ; default enemy set unless the level has one
            stz    SsetOff          ; ...and default scenery set
            stz    BdSetOff         ; no backdrops of its own
            stz    GndValid         ; first frame copies the ground in full
            stz    BackdropOfs      ; FTA's mountains
            lda    #DEFAULT_SPEED
            sta    ScrollSpeed
            stz    LevelActive
            stz    LevelEvtOn
            stz    LevelStep
            stz    LevelFrac
            stz    AmbDensity
            stz    AmbCount
            ldal   LEVEL_BASE
            cmp    #LEVEL_MAGIC1
            bne    :ilDone
            ldal   LEVEL_BASE+2
            cmp    #LEVEL_MAGIC2
            bne    :ilDone
            ldal   LEVEL_BASE+4
            and    #$00FF
            cmp    #LEVEL_VERSION
            bne    :ilDone
            ldal   LEVEL_BASE+6     ; initial speed
            jsr    SetSpeed
            ldal   LEVEL_BASE+8     ; offset of first event
            sta    LevelFirst
            sta    LevelEvt
            lda    #1
            sta    LevelActive
            sta    LevelEvtOn
            ldal   LEVEL_BASE+12    ; enemy set table offset (0 = default)
            sta    EsetOff
            ldal   LEVEL_BASE+14    ; scenery set table offset (0 = default)
            sta    SsetOff
            ldal   LEVEL_BASE+16    ; backdrop table offset (0 = none)
            sta    BdSetOff
            ldal   LEVEL_BASE+5     ; theme ($FF = keep)
            and    #$00FF
            jsr    SetTheme
:ilDone     jsr    LoadSets
            jsr    LoadBackdrops
            jsr    LoadSongs        ; the level's songs (MUSIC events)
            rts

; LoadBackdrops — load the level's backdrop files (table at LEVEL_BASE +
; BdSetOff: count byte, then GS/OS paths: length word + 'BACK/NAME.BD')
; into backdrops 1.., at BD_BASE + n * BD_STRIDE. Each is zeroed first, so
; a missing file shows plain sky.
LoadBackdrops
            rep    #$30
            lda    BdSetOff
            BEQL   :lbRts
            tax
            ldal   LEVEL_BASE,x     ; count
            and    #$00FF
            cmp    #BD_MAX+1
            bcc    :lbCnt
            lda    #BD_MAX
:lbCnt      sta    _bdLeft
            inx                     ; first path
            stx    _bdPos
            lda    #BD_STRIDE       ; backdrop 1
            sta    _bdDest
:lbNext     lda    _bdLeft
            BEQL   :lbRts
            ldx    _bdDest          ; zero it: missing file = plain sky
            ldy    #BD_SIZE/2
            lda    #0
:lbZero     stal   BD_BASE,x
            inx
            inx
            dey
            bne    :lbZero
            lda    #LEVEL_BASE      ; path: in the level file
            clc
            adc    _bdPos
            sta    LF_Path
            lda    #^LEVEL_BASE
            sta    LF_Path+2
            lda    _bdDest
            sta    LF_DestAddr
            lda    #^BD_BASE
            sta    LF_DestAddr+2
            lda    #$FFFF
            sta    FileIdx          ; not an AssetTbl file
            ldx    _bdPos
            ldal   LEVEL_BASE,x     ; path length
            clc
            adc    #2
            adc    _bdPos
            sta    _bdPos
            jsr    LoadOneFile
            rep    #$30
            lda    _bdDest
            clc
            adc    #BD_STRIDE
            sta    _bdDest
            dec    _bdLeft
            bra    :lbNext
:lbRts      rts

_bdLeft     ds     2
_bdPos      ds     2
_bdDest     ds     2
BdSetOff    da     0
BackdropOfs da     0                ; backdrop n * BD_STRIDE (Mountain_Rout's X base)

; SetSpeed — A = speed in Z units/frame, clamped to SPEED_MIN..SPEED_MAX
SetSpeed
            cmp    #SPEED_MIN
            bcs    :ssLoOk
            lda    #SPEED_MIN
:ssLoOk     cmp    #SPEED_MAX+1
            bcc    :ssHiOk
            lda    #SPEED_MAX
:ssHiOk     sta    ScrollSpeed
            rts

; SetTheme — A = stage theme index; out-of-range values are ignored
SetTheme
            cmp    #NUM_STAGES
            bcs    :stRts
            sta    CurrentStage
            jsr    ApplyStageTheme
            rep    #$30
:stRts      rts

; RunLevel — advance the distance counter, then fire every event whose
; distance has been reached. Called once per frame from Shape_Action.
RunLevel
            rep    #$30
            lda    LevelActive
            BEQL   :rlRts
            ; LevelStep += (LevelFrac + ScrollSpeed) >> 4, keep the fraction
            lda    LevelFrac
            clc
            adc    ScrollSpeed
            pha
            and    #$000F
            sta    LevelFrac
            pla
            lsr
            lsr
            lsr
            lsr
            clc
            adc    LevelStep
            sta    LevelStep
:rlNext     lda    LevelEvtOn
            BEQL   :rlRts
            ldx    LevelEvt
            ldal   LEVEL_BASE,x     ; event distance (steps)
            cmp    LevelStep
            BEQL   :rlFire
            BCSL   :rlRts           ; not reached yet (events are sorted)
:rlFire     ldal   LEVEL_BASE+3,x   ; event length
            and    #$00FF
            cmp    #4
            BCCL   :rlStop          ; malformed: stop rather than spin
            sta    _lvLen
            ldal   LEVEL_BASE+2,x   ; opcode
            and    #$00FF
            cmp    #LOP_END
            BEQL   :rlStop
            cmp    #LOP_LOOP
            BEQL   :rlLoop
            cmp    #LOP_SPEED
            BEQL   :rlSpeed
            cmp    #LOP_AMBIENT
            BEQL   :rlAmb
            cmp    #LOP_PLACE
            BEQL   :rlPlace
            cmp    #LOP_THEME
            BEQL   :rlTheme
            cmp    #LOP_WAVE
            BEQL   :rlWave
            cmp    #LOP_FORMATION
            BEQL   :rlForm
            cmp    #LOP_BOSS
            BEQL   :rlBoss
            cmp    #LOP_WAITBOSS
            BEQL   :rlWaitB
            cmp    #LOP_TEXT
            BEQL   :rlText
            cmp    #LOP_BACKDROP
            BEQL   :rlBack
            cmp    #LOP_MUSIC
            BEQL   :rlMusic
            BRL    :rlSkip          ; unknown opcode: skip it by length
:rlMusic    ldal   LEVEL_BASE+5,x   ; flags: bit0 = a boss's song
            and    #$0001
            sta    SongBackAtBossKill
            ldal   LEVEL_BASE+4,x   ; slot (LoadSongs; $FF = not loaded)
            and    #$00FF
            jsr    PlaySong
            BRL    :rlSkip
:rlWaitB    lda    BossActive       ; boss still alive: stay on this event
            BNEL   :rlRts           ; (distance keeps counting meanwhile)
            BRL    :rlSkip
:rlBack     ldal   LEVEL_BASE+4,x   ; backdrop 0-6
            and    #$00FF
            cmp    #BD_MAX+1
            BCSL   :rlSkip          ; out of range: ignored
            xba                     ; x BD_STRIDE ($2000)
            asl
            asl
            asl
            asl
            asl
            sta    BackdropOfs
            BRL    :rlSkip
:rlText     jsr    LevelText
            BRL    :rlSkip
:rlWave     jsr    LevelWave
            BRL    :rlSkip
:rlForm     jsr    LevelFormation
            BRL    :rlSkip
:rlBoss     jsr    LevelBoss
            BRL    :rlSkip
:rlSpeed    ldal   LEVEL_BASE+4,x
            jsr    SetSpeed
            BRL    :rlSkip
:rlTheme    ldal   LEVEL_BASE+4,x
            and    #$00FF
            jsr    SetTheme
            BRL    :rlSkip
:rlAmb      jsr    LevelAmbient
            BRL    :rlSkip
:rlPlace    ldal   LEVEL_BASE+4,x   ; type
            and    #$00FF
            sta    _spType
            ldal   LEVEL_BASE+5,x   ; flags
            and    #$00FF
            sta    _spFlags
            ldal   LEVEL_BASE+6,x   ; x offset (signed word)
            sta    _spX
            ldal   LEVEL_BASE+8,x   ; altitude
            and    #$00FF
            sta    _spAlt
            jsr    SpawnScenery     ; carry set = no free slot (dropped)
:rlSkip     lda    LevelEvt
            clc
            adc    _lvLen
            sta    LevelEvt
            brl    :rlNext
:rlLoop     lda    LevelFirst       ; restart the timeline at distance 0
            sta    LevelEvt
            stz    LevelStep
            stz    LevelFrac
            rts                     ; resume next frame
:rlStop     stz    LevelEvtOn       ; no more events; ambient carries on
:rlRts      rts

; LevelAmbient — load an AMBIENT event (X = event offset) into AmbDensity,
; AmbSpread, AmbCount and AmbTbl (4 bytes per entry: type, cumWeight,
; altMin, altMax).
LevelAmbient
            ldal   LEVEL_BASE+4,x   ; density
            and    #$00FF
            sta    AmbDensity
            ldal   LEVEL_BASE+5,x   ; spread (clamped to 127 for the multiply)
            and    #$00FF
            cmp    #128
            bcc    :laSprOk
            lda    #127
:laSprOk    sta    AmbSpread
            ldal   LEVEL_BASE+6,x   ; mix entry count
            and    #$00FF
            cmp    #AMB_MAX+1
            bcc    :laCntOk
            lda    #AMB_MAX
:laCntOk    sta    AmbCount
            asl                     ; words to copy = count * 2
            beq    :laDone
            sta    _lvTmp
            ldy    #0
:laCopy     ldal   LEVEL_BASE+8,x
            sta    AmbTbl,y
            inx
            inx
            iny
            iny
            dec    _lvTmp
            bne    :laCopy
:laDone     rts

; AmbientSpawn — random scenery from the current AMBIENT settings.
; Each free scenery slot beyond AMB_RESERVE gets one roll per frame,
; succeeding with probability AmbDensity/256. Uses _ambFree from the
; scenery loop in Shape_Action.
AmbientSpawn
            rep    #$30
            lda    AmbDensity
            BEQL   :asRts
            lda    AmbCount
            BEQL   :asRts
            lda    _ambFree
            sec
            sbc    #AMB_RESERVE
            BEQL   :asRts
            BMIL   :asRts
            sta    _ambTries
:asTry      jsr    Rand8
            cmp    AmbDensity
            BCSL   :asNext          ; roll failed
            ; Pick a mix entry: first with r < cumWeight; last is catch-all
            jsr    Rand8
            sta    _lvTmp
            ldy    #0
            ldx    AmbCount
:asPick     dex
            beq    :asGot
            lda    AmbTbl+1,y       ; cumWeight (low byte)
            and    #$00FF
            cmp    _lvTmp
            beq    :asPickN         ; cum == r: not below, keep looking
            bcs    :asGot           ; cum > r: this one
:asPickN    iny
            iny
            iny
            iny
            bra    :asPick
:asGot      lda    AmbTbl,y
            and    #$00FF
            sta    _spType
            ; Altitude = altMin + (r * (altMax - altMin + 1)) >> 8
            lda    AmbTbl+3,y
            and    #$00FF
            sec
            sbc    AmbTbl+2,y       ; low byte: altMax - altMin
            and    #$00FF
            sta    _lvTmp           ; range - 1 (0-255)
            lda    AmbTbl+2,y
            and    #$00FF
            sta    _spAlt           ; altMin
            lda    _lvTmp
            beq    :asAltDone       ; fixed altitude
            inc
            cmp    #256
            bcc    :asAltMul
            jsr    Rand8            ; full 0-255 range
            bra    :asAltAdd
:asAltMul   phy
            tay                     ; Y = range (1-255)
            jsr    Rand8
            jsr    MULTI            ; A = r * range
            xba
            and    #$00FF           ; >> 8
            ply
:asAltAdd   clc
            adc    _spAlt
            sta    _spAlt
:asAltDone
            ; X offset: bell curve in -spread..+spread (average of 2 rolls)
            jsr    Rand8
            sta    _lvTmp
            jsr    Rand8
            clc
            adc    _lvTmp
            lsr                     ; 0-255, peaks at 128
            pha
            lda    AmbSpread
            asl                     ; 2 * spread (<= 254)
            tay
            pla
            jsr    MULTI            ; bell * 2*spread
            xba
            and    #$00FF           ; >> 8 → 0..2*spread
            sec
            sbc    AmbSpread
            sta    _spX
            stz    _spFlags
            jsr    SpawnScenery
:asNext     dec    _ambTries
            BNEL   :asTry
:asRts      rts

; Rand8 — 8 fresh LFSR bits in A (0-255). ALEA only shifts one bit per
; call, so consecutive ALEA values are strongly correlated.
Rand8       phx
            ldx    #8
:r8Loop     jsr    ALEA
            dex
            bne    :r8Loop
            plx
            and    #$00FF
            rts

; SpawnScenery — place one object at the horizon in a free scenery slot.
; In:  _spType (nature), _spX (signed offset from camera), _spAlt,
;      _spFlags (bit 0 = indestructible)
; Out: carry clear = spawned (X = ObjArray offset), carry set = no free slot
SpawnScenery
            rep    #$30
            ldx    #0
:spFind     lda    ObjArray+S_Profondeur,x
            bmi    :spFound
            txa
            clc
            adc    #OBJ_SIZE
            tax
            cpx    #SCENERY_END*OBJ_SIZE
            bcc    :spFind
            sec
            rts
:spFound    dec    _ambFree
            lda    _spType
            sta    ObjArray+S_Nature,x
            lda    _spAlt
            sta    ObjArray+S_Altitude,x
            lda    _spX
            clc
            adc    Coordonnee_X
            sta    ObjArray+S_Coor_Hori,x
            ; Start at the type's farthest depth (ShapeInfo maxDepth - 1)
            lda    _spType
            jsr    NatToIdx2        ; type index * 2
            sta    _lvTmp2
            tay
            lda    ObjFlags,y
            and    #OF_INDESTR
            beq    :spNoInd
            lda    #1
            tsb    _spFlags         ; the type is always indestructible
:spNoInd    lda    _lvTmp2
            asl                     ; * 4
            clc
            adc    _lvTmp2          ; * 6 = ShapeInfo offset
            tay
            lda    ShapeInfo+2,y
            and    #$00FF           ; maxDepth
            dec
            sta    ObjArray+S_Profondeur,x
            asl
            asl
            asl
            asl
            ora    #$000F           ; Z at the far edge of that depth
            sta    ObjZ,x
            ; Indestructible flag → SlotIndestr bit for this slot
            txa
            lsr
            lsr                     ; slot * 2
            tay
            lda    SlotBitTbl,y
            sta    _lvTmp2
            lda    _spFlags
            and    #$0001
            beq    :spDestr
            lda    _lvTmp2
            ora    SlotIndestr
            bra    :spSetF
:spDestr    lda    _lvTmp2
            eor    #$FFFF
            and    SlotIndestr
:spSetF     sta    SlotIndestr
            clc
            rts

;
; ---------------------------------------------------------------------
; Waves and paths (docs/level-format.md, "Enemy paths and waves")
; Path data lives in the level file: frame count (word), loop frame
; (word, $FFFF = none), then 4 bytes per frame: x (signed), alt, z, flags.
; Per enemy slot (word index = (ObjArray offset - ENEMY_START*8) / 4):
;   EnPath   path offset in the level file (0 = not a wave enemy)
;   EnFrame  next path frame;  EnDelay frames before it appears
;   EnXOfs   member x offset;  EnMirror 1 = flip x
; ---------------------------------------------------------------------

; LevelWave — WAVE event (X = event offset): reserve enemy slots and
; stagger the members. type +4, path +5, count +6, interval +7, dx +8,
; flags +9, x +10.
LevelWave
            stz    _wvForm
LevelWaveCommon
            rep    #$30
            stx    _wvEvt
            ldal   LEVEL_BASE+10    ; path table offset
            BEQL   :lwRts           ; no paths in this level
            tay
            lda    _wvEvt
            tax
            ldal   LEVEL_BASE+5,x   ; path index
            and    #$00FF
            sta    _wvTmp
            tyx
            ldal   LEVEL_BASE,x     ; path count
            cmp    _wvTmp
            BEQL   :lwRts           ; index out of range
            BCCL   :lwRts
            lda    _wvTmp
            asl
            clc
            adc    #2
            sta    _wvTmp
            tya
            clc
            adc    _wvTmp
            tax
            ldal   LEVEL_BASE,x     ; this path's offset
            sta    _wvPath
            ldx    _wvEvt
            ldal   LEVEL_BASE+4,x
            and    #$00FF
            sta    _wvType
            ldal   LEVEL_BASE+6,x
            and    #$00FF
            sta    _wvCount
            ldal   LEVEL_BASE+7,x
            and    #$00FF
            sta    _wvInterval
            ldal   LEVEL_BASE+8,x   ; dx (signed byte)
            and    #$00FF
            cmp    #$80
            bcc    :lwDxOk
            ora    #$FF00
:lwDxOk     sta    _wvDx
            ldal   LEVEL_BASE+9,x
            and    #$00FF
            sta    _wvFlags
            ldal   LEVEL_BASE+7,x   ; formation: flags in the header pad byte
            ldy    _wvForm
            bne    :lwSightF
            lda    _wvFlags
:lwSightF   and    #$0004           ; bit 2: play 'sight' as each member appears
            sta    _wvSight
            ldal   LEVEL_BASE+10,x  ; x (signed word)
            sta    _wvX
            lda    _wvForm
            BNEL   :lwForm
            ; Classic wave: member i starts i*interval frames after the
            ; first, at x + i*dx
            lda    #1
            sta    _wvDelay         ; first member appears next frame
            stz    _wvMember
            stz    _wvAltOfs
:lwMember   ; mirror: all members (bit 0), or odd members (bit 1)
            lda    _wvFlags
            and    #$0001
            bne    :lwMir
            lda    _wvFlags
            and    #$0002
            beq    :lwMir           ; A = 0: not mirrored
            lda    _wvMember
            and    #$0001
:lwMir      sta    _wvMir
            jsr    ReserveEnemy
            bcs    :lwRts           ; no free slot: remaining members dropped
            lda    _wvDelay
            clc
            adc    _wvInterval
            sta    _wvDelay
            lda    _wvX
            clc
            adc    _wvDx
            sta    _wvX
            inc    _wvMember
            lda    _wvMember
            cmp    _wvCount
            bcc    :lwMember
:lwRts      rts
            ; Formation: one 6-byte record per member at +8:
            ; x (word), alt offset (signed byte), delay, mirror, pad
:lwForm     lda    _wvEvt
            clc
            adc    #8
            sta    _wvRec
            stz    _wvMember
:lwFMember  ldx    _wvRec
            ldal   LEVEL_BASE,x     ; x
            sta    _wvX
            ldal   LEVEL_BASE+2,x   ; alt offset (signed byte)
            and    #$00FF
            cmp    #$80
            bcc    :lwFAlt
            ora    #$FF00
:lwFAlt     sta    _wvAltOfs
            ldal   LEVEL_BASE+3,x   ; delay
            and    #$00FF
            inc                     ; appears delay+1 frames after the event
            sta    _wvDelay
            ldal   LEVEL_BASE+4,x   ; mirror
            and    #$00FF
            sta    _wvMir
            jsr    ReserveEnemy
            bcs    :lwRts
            lda    _wvRec
            clc
            adc    #6
            sta    _wvRec
            inc    _wvMember
            lda    _wvMember
            cmp    _wvCount
            bcc    :lwFMember
            rts

; LevelFormation — FORMATION event (X = event offset): like WAVE, but each
; member's x, altitude offset, start delay and mirroring come from a table
LevelFormation
            lda    #1
            sta    _wvForm
            jmp    LevelWaveCommon

; ReserveEnemy — reserve a free enemy slot for a wave member (hidden until
; its start frame). In: _wvType, _wvPath, _wvX, _wvAltOfs, _wvDelay, _wvMir.
; Out: carry set = no free slot.
ReserveEnemy
            ldx    #ENEMY_START*OBJ_SIZE
:reFind     lda    ObjArray+S_Profondeur,x
            cmp    #$FFFF
            bne    :reBusy
            txa
            sec
            sbc    #ENEMY_START*OBJ_SIZE
            lsr
            lsr
            tay
            lda    EnPath,y
            beq    ReserveAt
:reBusy     txa
            clc
            adc    #OBJ_SIZE
            tax
            cpx    #BULLET_START*OBJ_SIZE
            bcc    :reFind
            sec
            rts
; ReserveAt — reserve enemy slot X (ObjArray offset) for a path enemy.
; Same inputs as ReserveEnemy. Out: carry clear.
ReserveAt   txa
            sec
            sbc    #ENEMY_START*OBJ_SIZE
            lsr
            lsr
            tay                     ; En* word index
            jsr    ClearSlotFlags   ; start unshielded (keeps X, Y)
            lda    _wvType
            sta    ObjArray+S_Nature,x
            lda    #RESERVED_DEPTH
            sta    ObjArray+S_Profondeur,x
            stz    ObjArray+S_Altitude,x
            lda    Coordonnee_X
            sta    ObjArray+S_Coor_Hori,x
            lda    _wvPath
            sta    EnPath,y
            lda    #0
            sta    EnFrame,y
            lda    _wvDelay
            sta    EnDelay,y
            lda    _wvX
            sta    EnXOfs,y
            lda    _wvAltOfs
            sta    EnAltOfs,y
            lda    _wvSight
            sta    EnSight,y
            lda    _wvMir
            sta    EnMirror,y
            lda    #0
            sta    EnOpen,y
            clc
            rts

;
; ---------------------------------------------------------------------
; Level boss (docs/level-format.md, "Bosses"). The head is a path enemy
; (WaveEnemy) in the lowest slot of its run, so shots test it before the
; body; body segment k is k slots above it. Their
; positions are NOT simulated here: the compiler precomputes, for every
; head path frame, where each segment goes so the chain stays visually
; contiguous (fixed on-screen spacing, perspective-aware). BossUpdate only
; copies them. Body table in the level file: segments (byte), frames
; (word), then per frame, per segment: x (signed), alt, z, flags
; (bit 0 = moving away: Back sprites, else Mid).
; ---------------------------------------------------------------------

; LevelBoss — BOSS event (X = event offset): type +4, path +5, segments +6,
; health +7, x +8 (word), body table offset +10 (word)
LevelBoss
            rep    #$30
            lda    BossActive
            BNEL   :lbRts           ; one boss at a time
            stx    _wvEvt
            ldal   LEVEL_BASE+10    ; path table offset (header)
            BEQL   :lbRts
            tay
            ldal   LEVEL_BASE+5,x   ; path index
            and    #$00FF
            sta    _wvTmp
            tyx
            ldal   LEVEL_BASE,x     ; path count
            cmp    _wvTmp
            BEQL   :lbRts
            BCCL   :lbRts
            lda    _wvTmp
            asl
            clc
            adc    #2
            sta    _wvTmp
            tya
            clc
            adc    _wvTmp
            tax
            ldal   LEVEL_BASE,x
            sta    _wvPath
            ldx    _wvEvt
            ldal   LEVEL_BASE+4,x
            and    #$00FF
            sta    _wvType
            ldal   LEVEL_BASE+6,x
            and    #$00FF
            sta    BossSegs
            ldal   LEVEL_BASE+7,x
            and    #$00FF
            sta    BossHealth
            sta    BossMaxHealth
            ldal   LEVEL_BASE+8,x
            sta    _wvX
            sta    BossXOfs
            ldal   LEVEL_BASE+10,x
            sta    BossBody
            ; Find BossSegs+1 consecutive free enemy slots
            ldx    #ENEMY_START*OBJ_SIZE
:lbTry      stx    _lbStart
            lda    BossSegs
            asl
            asl
            asl                     ; segs * OBJ_SIZE
            clc
            adc    _lbStart         ; head slot
            cmp    #BULLET_START*OBJ_SIZE
            BCSL   :lbRts           ; no room
            lda    BossSegs
            inc
            sta    _lbLeft
:lbChk      lda    ObjArray+S_Profondeur,x
            cmp    #$FFFF
            bne    :lbNext
            txa
            sec
            sbc    #ENEMY_START*OBJ_SIZE
            lsr
            lsr
            tay
            lda    EnPath,y
            bne    :lbNext
            txa
            clc
            adc    #OBJ_SIZE
            tax
            dec    _lbLeft
            bne    :lbChk
            bra    :lbFound
:lbNext     lda    _lbStart
            clc
            adc    #OBJ_SIZE
            tax
            bra    :lbTry
:lbFound    ; Body: the slots after the head (hidden until the head appears)
            lda    _lbStart
            clc
            adc    #OBJ_SIZE
            tax
            lda    BossSegs
            sta    _lbLeft
:lbBody     jsr    ClearSlotFlags
            txa
            lsr
            lsr
            tay
            lda    SlotBitTbl,y     ; body absorbs shots (indestructible)
            ora    SlotIndestr
            sta    SlotIndestr
            lda    #DRAGON_BODY
            sta    ObjArray+S_Nature,x
            lda    #RESERVED_DEPTH
            sta    ObjArray+S_Profondeur,x
            stz    ObjArray+S_Altitude,x
            stz    ObjZ,x
            lda    Coordonnee_X
            sta    ObjArray+S_Coor_Hori,x
            txa
            clc
            adc    #OBJ_SIZE
            tax
            dec    _lbLeft
            bne    :lbBody
            ; Head: the first slot, on its path from the next frame
            lda    #1
            sta    _wvDelay
            stz    _wvAltOfs
            stz    _wvMir
            ldx    _lbStart
            stz    _wvSight         ; bosses arrive without the 'sight' sound
            jsr    ReserveAt        ; X = head slot (kept)
            stx    BossHeadSlot
            lda    #1
            sta    BossActive
            ; Boss palette (0 = none): save the slots' colours, show set 0
            ldx    _wvEvt
            ldal   LEVEL_BASE+12,x
            sta    BossPal
            beq    :lbRts
            tax
            ldal   LEVEL_BASE,x     ; colour sets
            and    #$00FF
            sta    BossPalCount
            ldal   LEVEL_BASE+1,x   ; frames per set
            and    #$00FF
            sta    BossPalEvery
            ldal   LEVEL_BASE+2,x   ; slots
            and    #$00FF
            asl
            sta    BossPalN2        ; slots * 2
            ldy    #0
:lbSave     tya
            clc
            adc    BossPal
            tax
            ldal   LEVEL_BASE+4,x   ; slot * 2
            tax
            ldal   SHR_PALETTES,x   ; palette 0's colour (the original)
            sta    BossPalSave,y
            iny
            iny
            cpy    BossPalN2
            bcc    :lbSave
            stz    BossPalPhase
            lda    BossPalEvery
            dec
            sta    BossPalTimer
            ; damage stages (frames per set 0): after the colour sets
            lda    BossPal
            clc
            adc    #4
            adc    BossPalN2        ; first colour set
            ldx    BossPalCount
:lbStg      clc
            adc    BossPalN2
            dex
            bne    :lbStg
            sta    BossPalStages
            jsr    BossPalApply
:lbRts      rts

; BossPalApply — write colour set BossPalPhase into the boss palette's
; slots, in all 16 palettes (sky bands and ground alike)
BossPalApply
            rep    #$30
            lda    BossPal
            clc
            adc    #4
            adc    BossPalN2        ; first colour set
            ldx    BossPalPhase
            beq    :bpaGo
:bpaMul     clc
            adc    BossPalN2
            dex
            bne    :bpaMul
:bpaGo      sta    _bpCols
            ldy    #0
:bpaLoop    tya
            clc
            adc    _bpCols
            tax
            ldal   LEVEL_BASE,x     ; colour
            sta    _bpColour
            tya
            clc
            adc    BossPal
            tax
            ldal   LEVEL_BASE+4,x   ; slot * 2
            tax
            lda    _bpColour
            jsr    BossPalStore
            iny
            iny
            cpy    BossPalN2
            bcc    :bpaLoop
            rts

; BossPalRestore — put back the colours the boss palette replaced
BossPalRestore
            rep    #$30
            lda    BossPal
            beq    :bprRts
            ldy    #0
:bprLoop    tya
            clc
            adc    BossPal
            tax
            ldal   LEVEL_BASE+4,x   ; slot * 2
            tax
            lda    BossPalSave,y
            jsr    BossPalStore
            iny
            iny
            cpy    BossPalN2
            bcc    :bprLoop
            stz    BossPal
:bprRts     rts

; BossPalTick — once per frame while the boss is up: next colour set
; every BossPalEvery frames
BossPalTick
            lda    BossPal
            beq    :bptRts
            lda    BossPalEvery
            beq    :bptRts          ; damage palette: changes on hits
            lda    BossPalCount
            cmp    #2
            bcc    :bptRts          ; one set: nothing to cycle
            dec    BossPalTimer
            bpl    :bptRts
            lda    BossPalEvery
            dec
            sta    BossPalTimer
            lda    BossPalPhase
            inc
            cmp    BossPalCount
            bcc    :bptSet
            lda    #0
:bptSet     sta    BossPalPhase
            jsr    BossPalApply
:bptRts     rts

; BossPalStore — A = colour, X = slot*2: store it in all 16 palettes
BossPalStore
            stal   SHR_PALETTES+$000,x
            stal   SHR_PALETTES+$020,x
            stal   SHR_PALETTES+$040,x
            stal   SHR_PALETTES+$060,x
            stal   SHR_PALETTES+$080,x
            stal   SHR_PALETTES+$0A0,x
            stal   SHR_PALETTES+$0C0,x
            stal   SHR_PALETTES+$0E0,x
            stal   SHR_PALETTES+$100,x
            stal   SHR_PALETTES+$120,x
            stal   SHR_PALETTES+$140,x
            stal   SHR_PALETTES+$160,x
            stal   SHR_PALETTES+$180,x
            stal   SHR_PALETTES+$1A0,x
            stal   SHR_PALETTES+$1C0,x
            stal   SHR_PALETTES+$1E0,x
            rts

_bpCols     ds     2
_bpColour   ds     2

; BossUpdate — once per frame after the enemy loop: put each body segment
; where the body table says for the head's current path frame.
BossUpdate
            rep    #$30
            lda    BossActive
            BEQL   :buRts
            jsr    BossPalTick
            ldx    BossHeadSlot
            lda    ObjArray+S_Nature,x
            and    #$00FF
            cmp    #DRAGON_HEAD
            BNEL   :buRts           ; exploding (BossKill)
            lda    ObjArray+S_Profondeur,x
            cmp    #$FFFF
            BEQL   BossLeave        ; the head's path ended
            cmp    #RESERVED_DEPTH
            BEQL   :buRts           ; head not on screen yet
            txa
            sec
            sbc    #ENEMY_START*OBJ_SIZE
            lsr
            lsr
            tay
            lda    EnLast,y         ; head's path frame this frame
            sta    _buTmp
            lda    #0
            ldy    BossSegs
:buMul      clc
            adc    _buTmp
            dey
            bne    :buMul           ; frame * segs
            asl
            asl                     ; * 4 bytes per segment
            clc
            adc    #3               ; skip segments (byte) + frames (word)
            clc
            adc    BossBody
            sta    _buEnt
            lda    BossHeadSlot
            sta    _buSlot
            lda    BossSegs
            sta    _buLeft
:buSeg      lda    _buSlot
            clc
            adc    #OBJ_SIZE        ; segment k is k slots above the head
            sta    _buSlot
            tay
            lda    ObjArray+S_Nature,y
            and    #$00FF
            cmp    #DRAGON_BODY
            beq    :buIsBody
            cmp    #DRAGON_BODY_B
            BNEL   :buNext          ; exploding
:buIsBody   ldx    _buEnt
            ldal   LEVEL_BASE,x     ; x (signed byte)
            and    #$00FF
            cmp    #$80
            bcc    :buXPos
            ora    #$FF00
:buXPos     clc
            adc    BossXOfs
            clc
            adc    Coordonnee_X     ; camera-relative, like the head
            sta    ObjArray+S_Coor_Hori,y
            ldal   LEVEL_BASE+1,x   ; alt
            and    #$00FF
            sta    ObjArray+S_Altitude,y
            ldal   LEVEL_BASE+2,x   ; z
            and    #$00FF
            sta    ObjZ,y
            lsr
            lsr
            lsr
            lsr
            sta    ObjArray+S_Profondeur,y
            ldal   LEVEL_BASE+3,x   ; flags: bit 0 = moving away
            and    #$0001
            beq    :buMid
            lda    #DRAGON_BODY_B
            bra    :buSetN
:buMid      lda    #DRAGON_BODY
:buSetN     sta    ObjArray+S_Nature,y
:buNext     lda    _buEnt
            clc
            adc    #4
            sta    _buEnt
            dec    _buLeft
            BNEL   :buSeg
:buRts      rts

; BossLeave — the head's path ended (WaveEnemy freed it): remove the body
BossLeave
            lda    BossHeadSlot
            sta    _buSlot
            lda    BossSegs
            sta    _buLeft
:blLoop     lda    _buSlot
            clc
            adc    #OBJ_SIZE
            sta    _buSlot
            tax
            jsr    ClearSlotFlags
            lda    #$FFFF
            sta    ObjArray+S_Profondeur,x
            dec    _buLeft
            bne    :blLoop
            jsr    BossPalRestore
            stz    BossActive
            rts

; BossHit — a shot hit the boss head (called from CheckCollisions; the
; shield check has already passed). Lose 1 health; at 0 the boss explodes.
BossHit
            rep    #$30
            lda    BossHealth
            beq    :bhKill
            dec
            sta    BossHealth
            beq    :bhKill
            ; damage palette: colour set for the hits taken so far
            lda    BossPal
            beq    :bhRts
            lda    BossPalEvery
            bne    :bhRts           ; a cycling palette, not by damage
            lda    BossMaxHealth
            sec
            sbc    BossHealth       ; hits taken
            clc
            adc    BossPalStages
            tax
            ldal   LEVEL_BASE,x
            and    #$00FF
            cmp    BossPalPhase
            beq    :bhRts
            sta    BossPalPhase
            jsr    BossPalApply
:bhRts      rts
:bhKill     jsr    BossKill
            rts

; BossKill — explode the head and every body segment
BossKill
            lda    SongBackAtBossKill ; the boss brought its own song: back
            beq    :bkSong          ; to the main one
            stz    SongBackAtBossKill
            phx
            phy
            lda    #0
            jsr    PlaySong
            ply
            plx
:bkSong     jsr    BossPalRestore   ; (the explosion in normal colours)
            stz    BossActive
            lda    BossHeadSlot
            sta    _buSlot
            lda    BossSegs
            inc
            sta    _buLeft          ; head + segments
:bkLoop     ldx    _buSlot
            lda    ObjArray+S_Profondeur,x
            bmi    :bkNext          ; inactive or reserved
            lda    #EXPLO_NATURE
            sta    ObjArray+S_Nature,x
            lda    #10
            sta    ObjArray+S_Altitude,x  ; explosion timer
            jsr    ClearSlotFlags
            txa
            sec
            sbc    #ENEMY_START*OBJ_SIZE
            lsr
            lsr
            tay
            lda    #0
            sta    EnPath,y         ; stop following the path
            sta    EnOpen,y
            sta    PathPtr,y
:bkNext     lda    _buSlot
            clc
            adc    #OBJ_SIZE
            sta    _buSlot
            dec    _buLeft
            bne    :bkLoop
            rts

_lbStart    ds     2
_lbLeft     ds     2
_buTmp      ds     2
_buEnt      ds     2
_buSlot     ds     2
_buLeft     ds     2

; WaveEnemy — move one wave enemy along its path. Y = En* word index,
; _Exploreur = ObjArray offset. Called once per frame from Shape_Action.
WaveEnemy
            rep    #$30
            sty    _wvIdx
            lda    EnDelay,y
            beq    :weRun
            dec
            sta    EnDelay,y
            beq    :weRun           ; appears this frame
            rts
:weRun      lda    EnSight,y        ; first frame of a 'sight' wave member
            beq    :weNoSight
            lda    #0
            sta    EnSight,y
            phy
            lda    #SFX_SIGHT
            jsr    PlaySfx
            ply
:weNoSight  lda    EnPath,y
            sta    _wvPath
            tax
            lda    EnFrame,y
            sta    _wvFrame
            ldal   LEVEL_BASE,x     ; path frame count
            sta    _wvTmp
            lda    _wvFrame
            cmp    _wvTmp
            bcc    :weSample
            ; path finished: free the slot
            ldx    _Exploreur
            jsr    ClearSlotFlags   ; drop any shield
            lda    #$FFFF
            sta    ObjArray+S_Profondeur,x
            lda    #0
            sta    EnPath,y
            rts
:weSample   asl
            asl                     ; frame * 4
            clc
            adc    #4               ; skip frame count + loop words
            adc    _wvPath
            tax                     ; X = this frame's sample
            lda    _wvFrame         ; the path frame used this frame
            sta    EnLast,y         ; (BossUpdate reads the body table by it)
            ldal   LEVEL_BASE+3,x   ; flags
            and    #$00FF
            sta    _wvFire
            and    #$0002           ; bit 1: play the open animation
            lsr
            sta    EnOpen,y
            ldal   LEVEL_BASE+1,x   ; alt
            and    #$00FF
            clc
            adc    EnAltOfs,y       ; member's altitude offset (formations)
            bpl    :weAltLo
            lda    #0
:weAltLo    cmp    #256
            bcc    :weAltOk
            lda    #255
:weAltOk    sta    _wvAlt
            ldal   LEVEL_BASE+2,x   ; z
            and    #$00FF
            sta    _wvZ
            ldal   LEVEL_BASE,x     ; x (signed byte)
            and    #$00FF
            cmp    #$80
            bcc    :weXPos
            ora    #$FF00
:weXPos     ldy    _wvIdx
            ldx    EnMirror,y
            beq    :weNoMir
            eor    #$FFFF
            inc
:weNoMir    clc
            adc    EnXOfs,y
            clc
            adc    Coordonnee_X     ; camera-relative, like scenery
            ldx    _Exploreur
            sta    ObjArray+S_Coor_Hori,x
            lda    _wvAlt
            sta    ObjArray+S_Altitude,x
            lda    _wvZ
            sta    ObjZ,x
            lsr
            lsr
            lsr
            lsr
            sta    ObjArray+S_Profondeur,x
            ; advance (loop or run off the end)
            lda    _wvFrame
            inc
            cmp    _wvTmp           ; past the last frame?
            bcc    :weStore
            ldx    _wvPath
            ldal   LEVEL_BASE+2,x   ; loop frame
            cmp    #$FFFF
            bne    :weStore         ; looping path: continue from there
            lda    _wvTmp           ; no loop: freed on the next frame
:weStore    sta    EnFrame,y
            ; Shield (flag bit 2): shots are stopped and the enemy survives,
            ; using the same per-slot indestructible bit as placed scenery
            lda    _wvFire
            and    #$0004
            sta    _wvTmp           ; non-zero = shielded this frame
            tya
            clc
            adc    #ENEMY_START*2   ; slot * 2 = SlotBitTbl index
            tax
            lda    SlotBitTbl,x
            ldx    _wvTmp
            beq    :weUnshield
            ora    SlotIndestr
            bra    :weShSet
:weUnshield eor    #$FFFF
            and    SlotIndestr
:weShSet    sta    SlotIndestr
            lda    _wvFire
            and    #$0001
            beq    :weRts
            jsr    SpawnEnemyBullet ; aimed at the Harrier (uses _Exploreur)
:weRts      rts

_wvEvt      ds     2
_wvTmp      ds     2
_wvPath     ds     2
_wvType     ds     2
_wvCount    ds     2
_wvInterval ds     2
_wvDx       ds     2
_wvFlags    ds     2
_wvX        ds     2
_wvDelay    ds     2
_wvMember   ds     2
_wvIdx      ds     2
_wvFrame    ds     2
_wvAlt      ds     2
_wvZ        ds     2
_wvFire     ds     2
_wvForm     ds     2
_wvRec      ds     2
_wvAltOfs   ds     2
_wvMir      ds     2
_wvSight    da     0                ; WAVE flag bit 2 / FORMATION flags bit 2

; NatToIdx2 — A = nature code → A = type index * 2 (ShapeInfo/ObjFlags order)
;   natures 0-2 → index 0-2;  $81+ → index 3+
NatToIdx2   and    #$00FF
            cmp    #$80
            bcc    :ntLow
            sec
            sbc    #$81-3
:ntLow      asl
            rts

; =====================================================================
; ClearSlotFlags — clear lock/indestructible bits for slot at X
; X = ObjArray byte offset (slot * OBJ_SIZE)
; =====================================================================
ClearSlotFlags
            phx
            phy
            txa
            lsr
            lsr                     ; slot*2 (SlotBitTbl word index)
            tax
            lda    SlotBitTbl,x
            eor    #$FFFF           ; invert mask
            and    SlotLocked
            sta    SlotLocked
            lda    SlotBitTbl,x
            eor    #$FFFF
            and    SlotIndestr
            sta    SlotIndestr
            ply
            plx
            rts

; =====================================================================
; SetBorder — A (8-bit) = border colour 0-15. $C034 is shared with the
; real-time clock: bits 5-7 control the clock chip, which also holds the
; battery RAM (Control Panel settings, slot assignments). Overwriting them
; while the system is talking to the clock can corrupt battery RAM, and the
; firmware then resets every setting to its default at the next boot. So:
; only the low 4 bits change, never during a clock transfer (bit 7 busy),
; with interrupts off, and only when the colour actually changes.
SetBorder   php
            sep    #$20
            and    #$0F
            cmp    _bordLast
            beq    :sbDone
            sta    _bordLast
            sei
:sbWait     ldal   $E0C034
            bmi    :sbWait          ; clock transfer in progress
            and    #$F0             ; keep the clock-control bits
            ora    _bordLast
            stal   $E0C034
:sbDone     plp
            rts
_bordLast   db     $FF              ; last colour written ($FF = none yet)

; ClearEnemyState — deactivate all enemy slots, clear paths, reset boss
; Called before spawning a new wave/boss from script.
; =====================================================================
ClearEnemyState
            rep    #$30
            lda    #0
            ldx    #0
:cesPath    sta    PathPtr,x
            sta    PathFrame,x
            sta    LingerTimer,x
            inx
            inx
            cpx    #NUM_ENEMY_SLOTS*2
            bcc    :cesPath
            jsr    BossPalRestore
            stz    BossActive
            lda    #$FFFF
            ldx    #ENEMY_START*OBJ_SIZE
:cesSlot    sta    ObjArray+S_Profondeur,x
            txa
            clc
            adc    #OBJ_SIZE
            tax
            cpx    #BULLET_START*OBJ_SIZE
            bcc    :cesSlot
            rts

; =====================================================================
; RunScript — process level script events for the current frame
; Reads events from the script pointed to by ScriptPtr.
; Events are sorted by frame number. Multiple events on the same frame
; are all executed. Advances GameFrame each call.
; =====================================================================
RunScript
            rep    #$30
            lda    ScriptActive
            beq    :rsDone
            lda    PlayerDead
            bne    :rsDone

:rsCheck    ; Compute effective address: Y = ScriptPtr + ScriptIdx
            lda    ScriptPtr
            clc
            adc    ScriptIdx
            tay
            ; Read next event's trigger frame
            lda    |0,y
            cmp    GameFrame
            bne    :rsAdvance          ; not yet (events are sorted, so done)
            ; Frame matches — read opcode
            lda    |2,y
            and    #$00FF
            cmp    #CMD_END
            beq    :rsEnd
            cmp    #CMD_WAVE
            beq    :rsWave
            cmp    #CMD_BOSS
            beq    :rsBoss
            cmp    #CMD_SCENERY
            beq    :rsScen
            ; Unknown opcode — skip (shouldn't happen)
            bra    :rsAdvance

:rsWave     jsr    ExecWave
            bra    :rsCheck            ; check for more events on same frame

:rsBoss     jsr    ExecBoss
            bra    :rsCheck

:rsScen     jsr    ExecScenery
            bra    :rsCheck

:rsEnd      ; Check loop: read header word from ScriptPtr+0
            ldy    ScriptPtr
            lda    |0,y
            cmp    #$FFFF
            beq    :rsStop             ; no loop
            ; Loop: reset frame counter and script index
            stz    GameFrame
            ; loopOffset is offset into event data (after 2-byte header)
            clc
            adc    #2                  ; skip header
            sta    ScriptIdx
            bra    :rsDone

:rsStop     stz    ScriptActive
            bra    :rsDone

:rsAdvance  inc    GameFrame
:rsDone     rts

; =====================================================================
; ExecWave — spawn an enemy wave from script event
; ScriptIdx points to: frame(w), CMD_WAVE, nature, speed, count,
;   startSlot, pathPtr(w), startDepth, startAlt(w),
;   horiBase(w), horiSpacing, frameStagger
; Total: 16 bytes per event
; =====================================================================
ExecWave
            rep    #$30
            jsr    ClearEnemyState

            ; Y = absolute address of event start
            lda    ScriptPtr
            clc
            adc    ScriptIdx
            tay
            ; Y+0,1 = frame, Y+2 = opcode, Y+3 = nature
            lda    |3,y
            and    #$00FF
            sta    _ewNature
            lda    |4,y             ; speed byte
            and    #$00FF
            xba                     ; speed in high byte
            ora    _ewNature        ; [speed:nature]
            sta    _ewNature
            lda    |5,y             ; count
            and    #$00FF
            sta    _ewCount
            lda    |6,y             ; startSlot
            and    #$00FF
            sta    _ewStartSlot
            lda    |7,y             ; pathPtr (word)
            sta    _ewPath
            lda    |9,y             ; startDepth
            and    #$00FF
            sta    _ewDepth
            lda    |10,y            ; startAlt (word)
            sta    _ewAlt
            lda    |12,y            ; horiBase (word)
            sta    _ewHoriBase
            lda    |14,y            ; horiSpacing (byte, signed)
            and    #$00FF
            cmp    #$80
            bcc    :ewSpPos
            ora    #$FF00
:ewSpPos    sta    _ewSpacing
            lda    |15,y            ; frameStagger
            and    #$00FF
            sta    _ewStagger

            ; Advance ScriptIdx past this 16-byte event
            lda    ScriptIdx
            clc
            adc    #16
            sta    ScriptIdx

            ; Spawn enemies
            lda    _ewStartSlot
            asl
            asl
            asl                     ; × OBJ_SIZE (8)
            tax                     ; X = ObjArray offset
            stz    _ewCounter      ; enemy counter (0,1,2...)
            lda    _ewHoriBase
            sta    _ewCurHori

:ewLoop     lda    _ewNature        ; [speed:nature]
            sta    ObjArray+S_Nature,x
            lda    _ewDepth
            sta    ObjArray+S_Profondeur,x
            lda    _ewAlt
            sta    ObjArray+S_Altitude,x
            lda    _ewCurHori
            clc
            adc    Coordonnee_X
            sta    ObjArray+S_Coor_Hori,x

            ; Set path if pathPtr != 0
            lda    _ewPath
            beq    :ewNoPath
            stx    _ewSaveX
            ; Compute path slot index from ObjArray offset
            txa
            sec
            sbc    #ENEMY_START*OBJ_SIZE
            lsr
            lsr                     ; /4 → word index
            tax
            lda    _ewPath
            sta    PathPtr,x
            ; Stagger: frame = (count-1 - counter) * stagger
            lda    _ewCount
            dec
            sec
            sbc    _ewCounter       ; (count-1) - counter
            sta    _ewTemp
            ; Multiply temp × stagger
            lda    _ewStagger
            beq    :ewNoStag
            sta    _ewMulB
            lda    _ewTemp
            sta    _ewMulA
            lda    #0
            ldy    _ewMulA
            beq    :ewMulDone
:ewMulLoop  clc
            adc    _ewMulB
            dey
            bne    :ewMulLoop
:ewMulDone  sta    _ewTemp
:ewNoStag
            ; Store PathFrame for this slot
            ldx    _ewSaveX
            txa
            sec
            sbc    #ENEMY_START*OBJ_SIZE
            lsr
            lsr
            tax
            lda    _ewTemp
            sta    PathFrame,x
            ldx    _ewSaveX
:ewNoPath
            ; Advance to next slot
            lda    _ewCurHori
            clc
            adc    _ewSpacing
            sta    _ewCurHori
            txa
            clc
            adc    #OBJ_SIZE
            tax
            inc    _ewCounter
            lda    _ewCounter
            cmp    _ewCount
            BCCL   :ewLoop
            rts

_ewNature   ds  2
_ewCount    ds  2
_ewStartSlot ds 2
_ewPath     ds  2
_ewDepth    ds  2
_ewAlt      ds  2
_ewHoriBase ds  2
_ewSpacing  ds  2
_ewStagger  ds  2
_ewCurHori  ds  2
_ewSaveX    ds  2
_ewCounter  ds  2
_ewTemp     ds  2
_ewMulA     ds  2
_ewMulB     ds  2

; =====================================================================
; ExecBoss — spawn boss from script event
; ScriptIdx points to: frame(w), CMD_BOSS, pad, bossDefPtr(w)
; Total: 5 bytes per event (padded to 6 for word alignment)
; =====================================================================
ExecBoss
            rep    #$30
            lda    ScriptPtr
            clc
            adc    ScriptIdx
            tay
            ; (the demo's boss is gone; see git tag demo-1. Skip the event.)
            lda    ScriptIdx
            clc
            adc    #6
            sta    ScriptIdx
            rts

; =====================================================================
; ExecScenery — spawn scripted scenery from script event
; ScriptIdx points to: frame(w), CMD_SCENERY, slot, nature,
;   depth, altitude, horiPos(w), flags
; Total: 10 bytes per event
; =====================================================================
ExecScenery
            rep    #$30
            lda    ScriptPtr
            clc
            adc    ScriptIdx
            tay
            ; Y+0,1=frame, Y+2=opcode, Y+3=slot
            lda    |3,y
            and    #$00FF
            sta    _esSlot
            lda    |4,y             ; nature
            and    #$00FF
            sta    _esNature
            lda    |5,y             ; depth
            and    #$00FF
            sta    _esDepth
            lda    |6,y             ; altitude
            and    #$00FF
            sta    _esAlt
            lda    |7,y             ; horiPos (word)
            sta    _esHori
            lda    |9,y             ; flags
            and    #$00FF
            sta    _esFlags

            ; Advance ScriptIdx past 10-byte event
            lda    ScriptIdx
            clc
            adc    #10
            sta    ScriptIdx

            ; Spawn into slot
            lda    _esSlot
            asl
            asl
            asl                         ; × OBJ_SIZE (8)
            tax
            lda    _esNature
            sta    ObjArray+S_Nature,x
            lda    _esDepth
            sta    ObjArray+S_Profondeur,x
            asl
            asl
            asl
            asl
            ora    #$000F           ; Z = depth*16 + 15 (top of that depth)
            sta    ObjZ,x
            lda    _esAlt
            sta    ObjArray+S_Altitude,x
            lda    _esHori
            clc
            adc    Coordonnee_X
            sta    ObjArray+S_Coor_Hori,x

            ; Set slot flags
            lda    _esSlot
            asl                         ; slot*2 (SlotBitTbl word index)
            tax
            lda    SlotBitTbl,x
            sta    _esTemp
            lda    _esFlags
            and    #$01                 ; bit 0 = locked
            beq    :esNoLock
            lda    _esTemp
            ora    SlotLocked
            sta    SlotLocked
:esNoLock   lda    _esFlags
            and    #$02                 ; bit 1 = indestructible
            beq    :esNoInd
            lda    _esTemp
            ora    SlotIndestr
            sta    SlotIndestr
:esNoInd    rts

_esSlot     ds  2
_esNature   ds  2
_esDepth    ds  2
_esAlt      ds  2
_esHori     ds  2
_esFlags    ds  2
_esTemp     ds  2

; =====================================================================
; SpawnEnemyBullet — spawn bullet at enemy's position heading to player
; Reads: _Exploreur (enemy slot ObjArray index)
; Uses fractional depth for smooth movement
; =====================================================================
SpawnEnemyBullet
            rep    #$30
            ; Find a free enemy bullet slot (20-27)
            ldx    #EBULLET_START*OBJ_SIZE
            ldy    #0               ; velocity array index
:sebFind    lda    ObjArray+S_Profondeur,x
            bmi    :sebGot          ; $FFFF = free
            txa
            clc
            adc    #OBJ_SIZE
            tax
            iny
            iny
            cpx    #MAX_OBJECTS*OBJ_SIZE
            bcc    :sebFind
            rts                      ; all slots full

:sebGot     ; Copy enemy's position to bullet
            stx    _sebSlot
            sty    _sebVelIdx
            ldx    _Exploreur
            lda    ObjArray+S_Coor_Hori,x
            sta    _sebEX
            lda    ObjArray+S_Profondeur,x
            sta    _sebEDepth
            lda    ObjArray+S_Altitude,x
            and    #$00FF
            sta    _sebEAlt

            ; Compute screen X offset of enemy:
            ; screenX = (enemyX - Coordonnee_X) * Decalage_Y[depth] / 16
            lda    _sebEX
            sec
            sbc    Coordonnee_X     ; signed world delta
            sta    _sebDX           ; save sign
            Inverse                  ; |delta|
            cmp    #$100
            bcc    :sebXOk
            lda    #$FF
:sebXOk     sep    #$30
            pha
            ldx    _sebEDepth
            ldy    Decalage_Y,x     ; perspective scale
            pla
            jsr    MULTI
            mx     %00
            lsr
            lsr
            lsr
            lsr                      ; /16 = screen columns
            ldx    _sebDX
            bpl    :sebSPos
            eor    #$FFFF
            inc
:sebSPos    ; A = signed screen X offset from center
            ldy    _sebVelIdx
            sta    EBulletScrX,y     ; store screen position

            ; screenDX = (playerScrX - enemyScrX) / totalFrames
            ; playerScrX = HarrierCol + 8 - $40 (sprites are centred on x)
            sta    _sebDX           ; save enemyScrX (signed)
            lda    HarrierCol
            clc
            adc    #8               ; Harrier centre
            sec
            sbc    #$40              ; player screen offset from center
            sec
            sbc    _sebDX            ; delta = playerScrX - enemyScrX
            sta    _sebDelta         ; save signed delta
            Inverse                  ; |delta|
            cmp    #$100
            bcc    :sebDXOk
            lda    #$FF
:sebDXOk    sep    #$30
            pha
            ldx    _sebEDepth
            ldy    EBulRecip,x
            pla
            jsr    MULTI
            mx     %00
            lsr
            lsr
            lsr
            lsr
            lsr
            lsr
            lsr
            lsr                      ; >> 8
            ; Apply sign from delta
            ldx    _sebDelta
            bpl    :sebDXStore
            eor    #$FFFF
            inc
:sebDXStore ldy    _sebVelIdx
            sta    EBulletScrDX,y

            ; Set up bullet object
            ldx    _sebSlot
            lda    _sebEX
            sta    ObjArray+S_Coor_Hori,x
            lda    _sebEDepth
            sta    ObjArray+S_Profondeur,x
            lda    #EBULLET_NATURE
            sta    ObjArray+S_Nature,x
            lda    _sebEAlt
            sta    ObjArray+S_Altitude,x

            ; Set depth approach timer
            ldy    _sebVelIdx
            lda    #EBUL_TICK-1
            sta    EBulletTimer,y

            ; Compute target altitude from player position
            lda    Ligne_Damier
            clc
            adc    #56
            sec
            sbc    HarrierRow
            bpl    :sebAltPos
            lda    #0
:sebAltPos  lsr
            sta    _sebTargetAlt

            ; Compute altitude velocity
            jsr    CalcBulletAltVel
            rts

_sebSlot    ds  2
_sebVelIdx  ds  2
_sebEX      ds  2
_sebEDepth  ds  2
_sebEAlt    ds  2
_sebTargetAlt ds 2
_sebDX      ds  2
_sebDelta   ds  2

; =====================================================================
; CalcBulletAltVel — compute altitude velocity for an enemy bullet
; Input:  _sebEDepth = integer spawn depth (1-9)
;         _sebEAlt   = altitude at spawn (unsigned)
;         Y          = velocity array index (0, 2, 4, or 6)
; Output: EBulletDAlt[Y] set
; Horizontal is handled by per-depth X table now.
; Input:  _sebEDepth = spawn depth
;         _sebEAlt   = altitude at spawn (unsigned)
;         _sebTargetAlt = target altitude at depth 0 (unsigned)
;         Y          = velocity array index
; Output: EBulletDAlt[Y] set
; =====================================================================
CalcBulletAltVel
            rep    #$30
            sty    _cbvIdx

            ; DAlt = (targetAlt - spawnAlt) / totalFrames
            ; delta = spawnAlt - targetAlt (positive = descend, negative = ascend)
            lda    _sebEAlt
            sec
            sbc    _sebTargetAlt
            sta    _cbvSign          ; save signed delta
            Inverse                   ; |delta|
            cmp    #$100
            bcc    :cbvAOk
            lda    #$FF
:cbvAOk     sep    #$30
            pha
            ldx    _sebEDepth
            ldy    EBulRecip,x
            pla
            jsr    MULTI
            mx     %00
            lsr
            lsr
            lsr
            lsr
            lsr
            lsr
            lsr
            lsr
            ; Ensure minimum velocity of 1 if there's a delta
            cmp    #0
            bne    :cbvGotMag
            ldx    _cbvSign
            beq    :cbvGotMag        ; delta was 0, velocity 0 is correct
            lda    #1
:cbvGotMag  ; Apply sign: if spawnAlt > targetAlt, negate (descend)
            ldx    _cbvSign
            bmi    :cbvStore         ; delta negative = ascending, keep positive
            beq    :cbvStore         ; delta zero
            eor    #$FFFF
            inc                       ; delta positive = descending, negate
:cbvStore   ldy    _cbvIdx
            sta    EBulletDAlt,y
            rts

_cbvSign    ds  2
_cbvIdx     ds  2

; Reciprocal table: EBulRecip[depth] = 256 / (depth * EBUL_TICK), so a
; bullet's sideways/vertical steering is spread over its whole flight
; (depth * EBUL_TICK frames). Computed from EBUL_TICK; depths 0-14.
EBulRecip   dfb    0                   ; depth 0: unused
            dfb    256/{1*EBUL_TICK}     ; depth 1
            dfb    256/{2*EBUL_TICK}     ; depth 2
            dfb    256/{3*EBUL_TICK}     ; depth 3
            dfb    256/{4*EBUL_TICK}     ; depth 4
            dfb    256/{5*EBUL_TICK}     ; depth 5
            dfb    256/{6*EBUL_TICK}     ; depth 6
            dfb    256/{7*EBUL_TICK}     ; depth 7
            dfb    256/{8*EBUL_TICK}     ; depth 8
            dfb    256/{9*EBUL_TICK}     ; depth 9
            dfb    256/{10*EBUL_TICK}     ; depth 10
            dfb    256/{11*EBUL_TICK}     ; depth 11
            dfb    256/{12*EBUL_TICK}     ; depth 12
            dfb    256/{13*EBUL_TICK}     ; depth 13
            dfb    256/{14*EBUL_TICK}     ; depth 14

; =====================================================================
; TestEnemyBullet — DEBUG: boss-style burst fire aimed at player
; Fires TEBUL_BURST bullets spaced TEBUL_INTERVAL frames apart,
; then pauses TEBUL_COOLDOWN frames before next burst.
; =====================================================================
TEBUL_DEPTH    equ  9            ; spawn depth
TEBUL_ALT      equ  $50          ; spawn altitude
TEBUL_SCR_X    equ  20           ; start screen offset from center
TEBUL_BURST    equ  4            ; bullets per burst
TEBUL_INTERVAL equ  2            ; frames between bullets in burst
TEBUL_COOLDOWN equ  60           ; frames between bursts

TestEnemyBullet
            rep    #$30

            ; Burst timer: count down each frame
            lda    _tebTimer
            beq    :tebReady
            dec
            sta    _tebTimer
            rts

:tebReady   ; Time to fire — find a free slot
            ldx    #EBULLET_START*OBJ_SIZE
            ldy    #0
:tebFind    lda    ObjArray+S_Profondeur,x
            bmi    :tebGotSlot
            txa
            clc
            adc    #OBJ_SIZE
            tax
            iny
            iny
            cpx    #MAX_OBJECTS*OBJ_SIZE
            bcc    :tebFind
            rts                       ; all slots full, try next frame

:tebGotSlot stx    _ebSaveX
            sty    _ebSaveY

            ; --- Compute screen-space trajectory ---
            lda    #TEBUL_SCR_X
            sta    EBulletScrX,y      ; screen X offset

            ; Target = player screen X
            lda    HarrierCol
            sec
            sbc    #$40
            sta    _tebTarget

            ; screenDX = (target - start) / totalFrames
            lda    _tebTarget
            sec
            sbc    #TEBUL_SCR_X
            sta    _tebDelta
            Inverse
            cmp    #$100
            bcc    :tebDClOk
            lda    #$FF
:tebDClOk   sep    #$30
            pha
            ldx    #TEBUL_DEPTH
            ldy    EBulRecip,x
            pla
            jsr    MULTI
            mx     %00
            lsr
            lsr
            lsr
            lsr
            lsr
            lsr
            lsr
            lsr
            ldx    _tebDelta
            bpl    :tebDXPos
            eor    #$FFFF
            inc
:tebDXPos   ldy    _ebSaveY
            sta    EBulletScrDX,y

            ; Convert initial screen X to world X
            lda    #TEBUL_SCR_X
            sep    #$30
            pha
            ldx    #TEBUL_DEPTH
            ldy    EBInvDecal,x
            pla
            jsr    MULTI
            mx     %00
            lsr
            lsr
            lsr
            lsr
            lsr
            lsr
            lsr
            lsr
            ldx    _ebSaveX
            clc
            adc    Coordonnee_X
            sta    ObjArray+S_Coor_Hori,x

            lda    #TEBUL_DEPTH
            sta    ObjArray+S_Profondeur,x
            lda    #EBULLET_NATURE
            sta    ObjArray+S_Nature,x
            lda    #TEBUL_ALT
            sta    ObjArray+S_Altitude,x

            ; Timer
            ldy    _ebSaveY
            lda    #EBUL_TICK-1
            sta    EBulletTimer,y

            ; Target altitude from player position
            lda    Ligne_Damier
            clc
            adc    #56
            sec
            sbc    HarrierRow
            bpl    :tebAltPos
            lda    #0
:tebAltPos  lsr
            sta    _sebTargetAlt

            lda    #TEBUL_ALT
            sta    _sebEAlt
            lda    #TEBUL_DEPTH
            sta    _sebEDepth
            ldy    _ebSaveY
            jsr    CalcBulletAltVel

            ; Advance burst counter
            inc    _tebBurstCnt
            lda    _tebBurstCnt
            cmp    #TEBUL_BURST
            bcc    :tebMore
            ; Burst complete — cooldown
            stz    _tebBurstCnt
            lda    #TEBUL_COOLDOWN
            sta    _tebTimer
            rts
:tebMore    ; More bullets in burst — short delay
            lda    #TEBUL_INTERVAL
            sta    _tebTimer
            rts

_tebTimer    ds  2
_tebBurstCnt ds  2

; =====================================================================
; Print_Shape — depth-sorted render (back to front: 15→0)
; Only draws trees (nature=0) for now.
; =====================================================================
Print_Shape
            rep    #$30
            ; One pass sorts the objects into a list per depth (slot order
            ; within a depth), instead of scanning every slot at each of
            ; the 16 depths. PsCnt: bytes used in each depth's list.
            ldx    #30
:psClr      stz    PsCnt,x
            dex
            dex
            bpl    :psClr
            ldx    #0
:psSort     lda    ObjArray+S_Profondeur,x
            cmp    #16
            bcs    :psSortN         ; free ($FFFF) or out of range
            asl
            tay                     ; Y = depth * 2
            lda    PsCnt,y
            inc
            inc
            sta    PsCnt,y
            clc
            adc    PsBase,y         ; end of this depth's list
            tay
            txa
            sta    PsList-2,y
:psSortN    txa
            clc
            adc    #OBJ_SIZE
            tax
            cpx    #MAX_OBJECTS*OBJ_SIZE
            bcc    :psSort

            lda    #15
            sta    _Profondeur
:psDepth    lda    _Profondeur
            asl
            tay
            lda    PsCnt,y
            BEQL   :psDepthN        ; nothing at this depth
            clc
            adc    PsBase,y
            sta    _psEnd
            lda    PsBase,y
            sta    _psPos
:psItem     ldy    _psPos
            lda    PsList,y
            tax
            ; This object is at the current depth — render it
            stx    _Exploreur

            ; Determine shape number from nature + depth (data-driven)
            lda    ObjArray+S_Nature,x
            and    #$00FF           ; mask off speed byte in high
            ; Map nature code → ShapeInfo table index (×6)
            cmp    #$80
            bcs    :psHiNat
            ; Low natures: 0=tree, 1=rock, 2=bush — index = nature * 6
            asl
            sta    _siIdx
            asl                     ; *4
            clc
            adc    _siIdx           ; *4 + *2 = *6
            bra    :psLookup
:psHiNat    ; High natures: $81=bullet(3), $82=explo(4), $83=ship(5),
            ;               $84=robot(6), $85=trident(7)
            sec
            sbc    #$81-3           ; $81→3, $82→4, etc.
            asl
            sta    _siIdx
            asl
            clc
            adc    _siIdx           ; *6
:psLookup   tay
            ; Behaviour flags for this type (_siIdx = type index * 2)
            phx
            ldx    _siIdx
            lda    ObjFlags,x
            sta    _siFlags
            plx
            ; Read ShapeInfo: baseShape, maxDepth, numAnim, animSpeed
            lda    ShapeInfo+0,y    ; baseShape
            sta    _siBase
            lda    ShapeInfo+2,y    ; maxDepth (low byte), numAnim (high byte)
            sta    _siMaxAnim
            lda    ShapeInfo+4,y    ; animSpeed (low byte)
            sta    _siSpeed

            ; Clamp depth to maxDepth-1. Compare against maxDepth (low byte)
            ; only: the old code compared against the whole word
            ; (numAnim*256 + maxDepth), so animated types (tridents, numAnim 4)
            ; were never clamped and far tridents drew robot shapes.
            lda    _siMaxAnim
            and    #$00FF
            sta    _siMaxD
            lda    ObjArray+S_Profondeur,x
            cmp    _siMaxD
            bcc    :psDepthOk
            lda    _siMaxD
            dec                     ; clamp to maxDepth-1
:psDepthOk  sta    _siDepth

            ; --- Enemy bullet? Custom animated lookup ---
            lda    ObjArray+S_Nature,x
            and    #$00FF
            cmp    #EBULLET_NATURE
            bne    :psNotEB
            ; Layout (tools/make_ebullet.py): depths 0-5 spin, 6 frames each
            ; (frame = depth*6 + spin); depths 6-14: one frame each (36+).
            lda    _siDepth
            cmp    #EB_SPIN_DEPTHS
            bcs    :psEBStatic
            asl
            sta    _siTmp6
            asl
            clc
            adc    _siTmp6          ; depth * 6
            sta    _siTmp6
            lda    AnimClock        ; spin: loop 0-5 (half a turn; the
            and    #$00FF           ; shot looks the same after 180 deg)
:psEBMod    cmp    #6
            bcc    :psEBModOk
            sec
            sbc    #6
            bra    :psEBMod
:psEBModOk  clc
            adc    _siTmp6
            bra    :psEBSet
:psEBStatic sec
            sbc    #EB_SPIN_DEPTHS
            clc
            adc    #EB_SPIN_DEPTHS*6
:psEBSet    clc
            adc    _siBase
            sta    _Nbr_Shape
            brl    :psProject
:psNotEB

            ; Per-depth animation (numAnim bit 7): 4 poses at each of the n
            ; nearest depths, always animating; farther depths are still
            lda    _siMaxAnim
            bpl    :psClassic
            xba
            and    #$007F           ; n = animated depths
            sta    _siTmp6
            lda    _siDepth
            cmp    _siTmp6
            bcs    :psPDStill
            asl
            asl                     ; depth * 4: this depth's poses
            clc
            adc    _siBase
            sta    _siBase
            bra    :psAnimOk
:psPDStill  lda    _siTmp6          ; still: base + 3n + depth
            asl
            clc
            adc    _siTmp6
            clc
            adc    _siDepth
            clc
            adc    _siBase
            sta    _Nbr_Shape
            brl    :psProject
:psClassic
            ; Check animation: if numAnim > 0 AND depth == 0
            lda    _siMaxAnim
            and    #$FF00           ; numAnim in high byte
            beq    :psNoAnim        ; 0 = no animation
            lda    _siDepth
            beq    :psAnimOk        ; depth 0: animate
            ; ...or a wave enemy whose path says it is open (any depth)
            cpx    #ENEMY_START*OBJ_SIZE
            BCCL   :psNoAnim
            cpx    #BULLET_START*OBJ_SIZE
            BCSL   :psNoAnim
            txa
            sec
            sbc    #ENEMY_START*OBJ_SIZE
            lsr
            lsr
            tay
            lda    EnOpen,y
            BEQL   :psNoAnim
:psAnimOk

            ; Ping-pong with delay: table-driven
            ; Sequence: 0,1,2,3,3,3,2,1  (period=8, hold 3 extra at peak)
            ; Index = (AnimClock >> speed) % PingPongLen
            lda    AnimClock 
            ldy    _siSpeed
            and    #$00FF
:psShiftSpd dey
            beq    :psShifted
            lsr
            bra    :psShiftSpd
:psShifted  ; A = AnimClock >> speed
            ; Modulo PingPongLen
:psMod      cmp    #PINGPONG_LEN
            bcc    :psModDone
            sec
            sbc    #PINGPONG_LEN
            bra    :psMod
:psModDone  tay
            lda    PingPongTbl,y
            and    #$00FF
            clc
            adc    _siBase
            sta    _Nbr_Shape
            brl    :psProject

:psNoAnim   ; Static: shape = base + numAnim + depth
            lda    _siMaxAnim
            xba                     ; numAnim → low byte
            and    #$00FF
            clc
            adc    _siDepth
            clc
            adc    _siBase
            sta    _Nbr_Shape

:psProject  ; === Perspective factor (x4) ===
            ; Enemy slots whose Z agrees with their depth use Z (smooth
            ; between depths); everything else uses the whole depth, which
            ; gives exactly the old Decalage_Y projection.
            lda    _Profondeur
            asl
            asl
            asl
            asl                    ; whole-depth Z
            cpx    #ENEMY_START*OBJ_SIZE
            bcc    :psZok
            cpx    #BULLET_START*OBJ_SIZE
            bcs    :psZok
            lda    ObjZ,x
            lsr
            lsr
            lsr
            lsr
            cmp    _Profondeur
            beq    :psZfine
            lda    _Profondeur
            asl
            asl
            asl
            asl
            bra    :psZok
:psZfine    lda    ObjZ,x
:psZok      and    #$00FF
            tay
            lda    DecZ4,y
            and    #$00FF
            sta    _dec4

            ; === Horizontal projection ===
            ; screen_col = |delta| * dec4 / 64, signed, + $40
            lda    ObjArray+S_Coor_Hori,x
            sec
            sbc    Coordonnee_X    ; signed delta
            sta    _horiDelta
            Inverse                ; make positive
            cmp    #$FF
            bcc    :psOkV
            lda    #$FF            ; clamp to 255
:psOkV      sep    #$30
            ldy    _dec4           ; perspective factor x4
            jsr    MULTI           ; A(8) × Y(8) → A(16)
            mx     %00            ; tell assembler: MULTI returns in 16-bit mode
            lsr
            lsr
            lsr
            lsr
            lsr
            lsr                    ; /64
            ldx    _horiDelta      ; test sign of original delta
            bpl    :psPos
            eor    #$FFFF
            inc                    ; negate
:psPos      clc
            adc    #$40            ; center on screen
            ; Anchor the sprite on its centre: x is the object's centre,
            ; so the left edge is half the sprite's width further left.
            sta    _plTmp
            ldx    _Nbr_Shape
            lda    Shape_Largeur,x
            and    #$00FF
            lsr                    ; width / 2
            eor    #$FFFF
            inc                    ; negate
            clc
            adc    _plTmp
            ; Bounds check (matches FTA):
            ; Accept $FFE0-$FFFF (partial left edge) and $0000-$007F
            cmp    #$FFE0            ; col >= -32?
            bcs    :psColOk          ; yes — accept (left-edge partial)
            cmp    #$80              ; col >= $80?
            BCSL   :psSkip           ; yes — off right / in sidebar
:psColOk
            sta    _Colonne_Shape

            ; === Altitude offset (16-bit, before entering 8-bit section) ===
            ; alt_pixels = altitude * scale / 32
            ; scale = Decalage_Y[depth], with floor of 12 for flying enemies only
            ldx    _Exploreur
            lda    ObjArray+S_Altitude,x
            and    #$00FF
            beq    :zeroAlt
            sep    #$30
            pha                    ; 8-bit altitude
            ldy    _dec4           ; Y = perspective scale x4
            ; OF_FLY types get a scale floor of 12 (x4 = 48; prevents horizon crush)
            lda    _siFlags
            and    #OF_FLY
            beq    :altScaleOk
            cpy    #48
            bcs    :altScaleOk
            ldy    #48
:altScaleOk pla
            jsr    MULTI          ; A(8) × Y(8) → A(16)
            mx     %00
            lsr
            lsr
            lsr
            lsr
            lsr
            lsr
            lsr                    ; /128
            bra    :storeAlt
:zeroAlt    lda    #0
:storeAlt   sta    _altOffset

            ; === Vertical projection ===
            ; row = Ligne_Damier + Decalage_Y[depth] - Shape_Hauteur[shape] - altOffset
            ldx    _Nbr_Shape      ; (16-bit X: shape numbers go past 255)
            lda    Shape_Hauteur,x
            and    #$00FF
            sta    _shpHt
            sep    #$30            ; 8-bit A,X,Y
            lda    _dec4           ; rows below horizon for this depth (x4)
            lsr
            lsr
            clc
            adc    Ligne_Damier    ; absolute screen row (bottom of shape)
            sec
            sbc    _shpHt          ; subtract sprite height → top row
            sec
            sbc    _altOffset      ; subtract altitude (lifts airborne objects)
            ; Row bounds check
            cmp    #200
            BCSL   :psSkip8        ; skip if row >= 200 (unsigned wraps too)
            ; Compiled sprites can't clip: skip one whose bottom would pass
            ; row 199, or it writes into the SCBs/palettes ($9D00+) and
            ; beyond (crashed with 38-row enemy bullets near the bottom).
            pha
            clc
            adc    Shape_Hauteur,x ; X = shape number: row + height
            BCSL   :psTooLow
            cmp    #201
            BCSL   :psTooLow
            pla

            rep    #$30
            and    #$00FF
            sta    _screenRow      ; save screen row for collision
            tax                    ; X = screen row

            ; --- Player collision: sprite box vs Harrier hitbox ---
            ; Hit when an OF_SOLID object reaches the player's plane this
            ; frame AND its drawn box overlaps the Harrier hitbox.
            lda    PlayerDead
            BNEL   :noPlHit        ; already dead
            lda    _siFlags
            and    #OF_SOLID
            BEQL   :noPlHit
            ; When: scenery uses Z (Z < max(16, ScrollSpeed), so fast
            ; speeds can't skip past depth 0); path enemies Z < 16; the rest
            ; (boss body, enemy bullets): depth 0
            ldx    _Exploreur
            cpx    #SCENERY_END*OBJ_SIZE
            bcc    :plhZ            ; scenery: Z rule
            cpx    #BULLET_START*OBJ_SIZE
            bcs    :plhEnDepth      ; bullets: depth rule
            txa                     ; enemy slot: wave enemies have Z
            sec
            sbc    #ENEMY_START*OBJ_SIZE
            lsr
            lsr
            tay
            lda    EnPath,y
            beq    :plhEnDepth
            lda    EnOpen,y         ; open (hovering in front): no hit
            BNEL   :noPlHit
            lda    #16              ; path enemies: Z < 16
            bra    :plhWin
:plhZ
            lda    ScrollSpeed
            cmp    #16
            bcs    :plhWin
            lda    #16
:plhWin     sta    _plTmp
            lda    ObjZ,x
            cmp    _plTmp
            BCSL   :noPlHit
            bra    :plhBox
:plhEnDepth lda    _Profondeur      ; boss body, bullets, old enemies:
            cmp    #1               ; only at depth 0 (closest)
            BCSL   :noPlHit
:plhBox     ; Horizontal (bytes). Columns can be negative (left overhang),
            ; so bias everything by $100 and compare unsigned.
            ldx    _Nbr_Shape
            lda    Shape_Largeur,x
            and    #$00FF
            bne    :plhW
            lda    #8               ; width unknown: assume 8 bytes
:plhW       clc
            adc    _Colonne_Shape
            clc
            adc    #$100
            sta    _plTmp           ; object right edge (exclusive) + bias
            lda    HarrierCol
            clc
            adc    #HIT_X0+$100
            cmp    _plTmp
            BCSL   :noPlHit         ; hitbox starts right of object
            lda    _Colonne_Shape
            clc
            adc    #$100
            sta    _plTmp           ; object left edge + bias
            lda    HarrierCol
            clc
            adc    #HIT_X1+$100
            cmp    _plTmp
            BEQL   :noPlHit
            BCCL   :noPlHit         ; hitbox ends left of object
            ; Vertical (rows): object rows [_screenRow, _screenRow+height)
            ldx    _Nbr_Shape
            lda    Shape_Hauteur,x
            and    #$00FF
            clc
            adc    _screenRow
            sta    _plTmp           ; object bottom (exclusive)
            lda    HarrierRow
            clc
            adc    #HIT_Y0
            cmp    _plTmp
            BCSL   :noPlHit         ; hitbox starts below object
            lda    HarrierRow
            clc
            adc    #HIT_Y1
            cmp    _screenRow
            BEQL   :noPlHit
            BCCL   :noPlHit         ; hitbox ends above object
            ; HIT! Check invincibility first
            lda    Invincible
            bne    :noPlHit          ; invincible → skip death
            lda    RespawnTimer
            bne    :noPlHit          ; just got back up → skip death
            ; Player is dead
            phx
            phy
            lda    #SFX_SCREAM
            jsr    PlaySfx
            ply
            plx
            lda    #1
            sta    PlayerDead
            lda    #48
            sta    DeathTimer
            lda    #13
            sta    Shape_Man
            ; Deactivate enemy bullets on hit (they disappear)
            ldx    _Exploreur
            lda    ObjArray+S_Nature,x
            and    #$00FF
            cmp    #EBULLET_NATURE
            bne    :plhKeep
            lda    #$FFFF
            sta    ObjArray+S_Profondeur,x
:plhKeep
:noPlHit
            ldx    _screenRow      ; restore screen row into X
            cpx    DirtyTop        ; track the highest row drawn this frame
            bcs    :dtOk
            stx    DirtyTop
:dtOk       lda    _Colonne_Shape  ; its columns [_mgL, _mgR), 0-128
            bpl    :slPos
            lda    #0
:slPos      sta    _mgL
            ldy    _Nbr_Shape
            lda    Shape_Largeur,y
            and    #$00FF
            bne    :swOk
            lda    #8
:swOk       clc
            adc    _Colonne_Shape  ; right edge (exclusive)
            bpl    :srPos
            lda    #0
:srPos      cmp    #128
            bcc    :srOk
            lda    #128
:srOk       sta    _mgR
            cpx    MtnTop          ; sprite reaches into the sky band?
            bcs    :skyOk
            lda    _mgL            ; widen the sky span to its columns
            cmp    SkyL
            bcs    :slOk
            sta    SkyL
:slOk       lda    _mgR
            cmp    SkyR
            bcc    :skyOk
            sta    SkyR
:skyOk      txa                     ; and its row groups (CopyLower)
            ldy    _shpHt
            jsr    MarkGrp
            ldx    _screenRow
            lda    _Nbr_Shape      ; A = shape number
            ldy    _Colonne_Shape  ; Y = column (byte offset)
            jsr    Draw_Shape
            bra    :psSkip
:psTooLow   pla                     ; (8-bit) drop the saved row
:psSkip8    rep    #$30

:psSkip     ldx    _Exploreur
:psNextO    lda    _psPos
            inc
            inc
            sta    _psPos
            cmp    _psEnd
            BCCL   :psItem
:psDepthN   dec    _Profondeur
            BPLL   :psDepth
            rts

; Print_Shape's per-depth object lists: depth d's list at PsList + PsBase[d]
PsCnt       ds     32
PsBase      da     0*MAX_OBJECTS*2,1*MAX_OBJECTS*2,2*MAX_OBJECTS*2,3*MAX_OBJECTS*2
            da     4*MAX_OBJECTS*2,5*MAX_OBJECTS*2,6*MAX_OBJECTS*2,7*MAX_OBJECTS*2
            da     8*MAX_OBJECTS*2,9*MAX_OBJECTS*2,10*MAX_OBJECTS*2,11*MAX_OBJECTS*2
            da     12*MAX_OBJECTS*2,13*MAX_OBJECTS*2,14*MAX_OBJECTS*2,15*MAX_OBJECTS*2
PsList      ds     16*MAX_OBJECTS*2
_psPos      ds     2
_psEnd      ds     2

; =====================================================================
; Draw_Shape — dispatch compiled sprite via TABLE_ROUT
;   A = shape number (TABLE_ROUT entry)
;   X = screen row
;   Y = column (byte offset in row)
; =====================================================================
Draw_Shape
            asl
            asl                    ; ×4
            clc
            adc    #TABLE_ROUT     ; low 16 bits of entry address
            stal   _dsJSL+1
            sep    #$20
            lda    #^TABLE_ROUT
            stal   _dsJSL+3        ; bank byte
            rep    #$20

            txa
            asl
            tax
            tya                    ; column byte offset
            clc
            adc    TBA,x           ; + row SHR address
            tay                    ; Y = SHR destination

_dsJSL      jsl    TABLE_ROUT      ; operand patched above
            rts

; =====================================================================
; MULTI — 8-bit × 8-bit → 16-bit multiply via lookup tables
; Input:  A = factor 1 (8-bit), Y = factor 2 (8-bit)
; Output: A = 16-bit product (returns in REP #$30 mode)
; Ported from FTA's SPACE.S
; =====================================================================
; Shift-and-add multiply: A(8) × Y(8) → A(16), at most 8 steps
; (keeps Y; clobbers X)
MULTI       rep    #$30
            and    #$00FF         ; A = factor 1, zero-extend
            sta    _PROD          ; shifted left each step
            tya
            and    #$00FF
            sta    _MULB          ; factor 2, shifted right each step
            lda    #0
:mulLoop    lsr    _MULB
            bcc    :mulSkip
            clc
            adc    _PROD
:mulSkip    asl    _PROD
            ldx    _MULB
            bne    :mulLoop
            rts

; =====================================================================
; ALEA — 16-bit LFSR pseudo-random number generator
; Returns random value in A (16-bit). Mixes in VBL counter for entropy.
; =====================================================================
ALEA        lda    RandSeed
            lsr
            bcc    :noTap
            eor    #$D008         ; primitive polynomial: x^16+x^15+x^13+x^4+1
:noTap      sta    RandSeed
            rts

RandSeed    da     $3ACE          ; initial seed (non-zero)

; MULTI temp variables
_NB1        ds     1
_NB2        ds     1
_PROD       ds     2
_MULB       ds     2
_dec4       ds     2

; Object system variables
_Profondeur ds     2
_Exploreur  ds     2
_Nbr_Shape  ds     2
_shpHt      ds     2               ; Shape_Hauteur[_Nbr_Shape] (Print_Shape)
_horiDelta  ds     2
_Colonne_Shape ds  2
_altOffset  ds  2
_screenRow  ds  2
_tempAlt    ds  2
_siIdx      ds  2               ; ShapeInfo index temp
_siFlags    ds  2               ; ObjFlags of the object being drawn
_siMaxD     ds  2               ; maxDepth of the object being drawn
_siTmp6     ds  2               ; enemy bullet frame temp
_plTmp      ds  2               ; player collision temp
_siBase     ds  2               ; ShapeInfo: baseShape
_siMaxAnim  ds  2               ; ShapeInfo: maxDepth (low) | numAnim (high)
_siSpeed    ds  2               ; ShapeInfo: animSpeed
_siDepth    ds  2               ; clamped depth
_siTemp     ds  2               ; temp for anim calc
_siAnim     ds  2               ; numAnim extracted
_pathPtr    ds  2               ; current path table address
_pathFrame  ds  2               ; current frame in path
_pathSlot   ds  2               ; enemy slot index (word offset into PathPtr/PathFrame)
_pathDataOfs ds 2               ; computed offset to current path frame data

; =====================================================================
; SetupLoadPalette — minimal palette for load indicator bar
; =====================================================================
SetupLoadPalette
            lda    #0
            ldx    #0
:clr        stal   SHR_PALETTES,x
            inx
            inx
            cpx    #$200
            bcc    :clr
            lda    #$00F0
            stal   SHR_PALETTES+2  ; color 1 = green
            lda    #$0F00
            stal   SHR_PALETTES+4  ; color 2 = red
            lda    #$0FF0
            stal   SHR_PALETTES+$12 ; color 9 = yellow (marker 1)
            lda    #$000F
            stal   SHR_PALETTES+$1A ; color D = blue (marker 2)
            lda    #$0FFF
            stal   SHR_PALETTES+$1E ; color F = white (marker 3)
            lda    #$0F0F
            stal   SHR_PALETTES+$14 ; color A = magenta (marker 4)
            lda    #$0888
            stal   SHR_PALETTES+$0A ; color 5 = gray (marker 5)
            rts

; =====================================================================
; SetupPalettes — set sprite and background colors in all palettes
;
; FTA copies palette 0 to all 16 palettes, then patches sky colors.
; For now: set sprite colors in palette 0 and copy to all palettes.
; =====================================================================
SetupPalettes
            ; First clear all palettes
            lda    #0
            ldx    #0
:clr        stal   SHR_PALETTES,x
            inx
            inx
            cpx    #$200
            bcc    :clr

            ; FTA game palette (from sprite .PIC files: ARBRE, ENEMI, MAN, etc.)
            ; Colors $4/$E are the two checkerboard stripe colors.
            lda    #$0000           ; 0: black (background/transparent)
            stal   SHR_PALETTES+$00
            lda    #$0000           ; 1: black (sidebar strip)
            stal   SHR_PALETTES+$02
            lda    #$0466           ; 2: blue-grey
            stal   SHR_PALETTES+$04
            lda    #$0449           ; 3: blue
            stal   SHR_PALETTES+$06
            lda    #$0ADA           ; 4: light green (checker light)
            stal   SHR_PALETTES+$08
            lda    #$0092           ; 5: green
            stal   SHR_PALETTES+$0A
            lda    #$0640           ; 6: red-brown
            stal   SHR_PALETTES+$0C
            lda    #$0699           ; 7: blue-grey
            stal   SHR_PALETTES+$0E
            lda    #$0D94           ; 8: orange/skin
            stal   SHR_PALETTES+$10
            lda    #$0FD4           ; 9: bright yellow (hair)
            stal   SHR_PALETTES+$12
            lda    #$0D40           ; A: red-orange (shirt)
            stal   SHR_PALETTES+$14
            lda    #$069D           ; B: medium blue (pants)
            stal   SHR_PALETTES+$16
            lda    #$00D4           ; C: green
            stal   SHR_PALETTES+$18
            lda    #$0062           ; D: dark green
            stal   SHR_PALETTES+$1A
            lda    #$07A7           ; E: medium green (checker dark)
            stal   SHR_PALETTES+$1C
            lda    #$0FFF           ; F: white
            stal   SHR_PALETTES+$1E

            ; Copy palette 0 to all other palettes (1-15)
            ldx    #0
:cppal      ldal   SHR_PALETTES+$00,x
            stal   SHR_PALETTES+$20,x
            stal   SHR_PALETTES+$40,x
            stal   SHR_PALETTES+$60,x
            stal   SHR_PALETTES+$80,x
            stal   SHR_PALETTES+$A0,x
            stal   SHR_PALETTES+$C0,x
            stal   SHR_PALETTES+$E0,x
            stal   SHR_PALETTES+$100,x
            stal   SHR_PALETTES+$120,x
            stal   SHR_PALETTES+$140,x
            stal   SHR_PALETTES+$160,x
            stal   SHR_PALETTES+$180,x
            stal   SHR_PALETTES+$1A0,x
            stal   SHR_PALETTES+$1C0,x
            stal   SHR_PALETTES+$1E0,x
            inx
            inx
            cpx    #$20
            bne    :cppal

            ; Apply stage theme (sky gradient + checker colors)
            jsr    ApplyStageTheme
            rts

; =====================================================================
; ApplyStageTheme — apply per-stage palette from StageThemes table
;
; Reads CurrentStage, indexes into StageThemes to get:
;   - 2 checker colors (palette 0 color $4, color $E; palette 1 swapped)
;   - 12 sky gradient colors (palettes 4-15: color 0, $4, $E)
;   - Color 1 = black in all sky palettes (sidebar)
; =====================================================================
ApplyStageTheme
            ; Calculate offset into StageThemes: CurrentStage * STAGE_SIZE
            lda    CurrentStage
            and    #$00FF
            ; STAGE_SIZE = 28 bytes (2 checker + 2 padding + 12 sky × 2)
            asl                        ; ×2
            sta    _stgOff
            asl                        ; ×4
            asl                        ; ×8
            asl                        ; ×16
            sec
            sbc    _stgOff             ; ×16 - ×2 = ×14
            asl                        ; ×28
            tax

            ; Checker colors: first 2 words in theme data
            lda    StageThemes+0,x     ; checker light color
            sta    _chkLight
            stal   SHR_PALETTES+$08    ; pal 0 color $4
            lda    StageThemes+2,x     ; checker dark color
            sta    _chkDark
            stal   SHR_PALETTES+$1C    ; pal 0 color $E

            ; Palette 1: swap checker colors
            lda    _chkLight
            stal   SHR_PALETTES+$3C    ; pal 1 color $E
            lda    _chkDark
            stal   SHR_PALETTES+$28    ; pal 1 color $4

            ; Sky gradient: 12 colors at offset +4 in theme data
            ; Each color → palette N: color 0, color $4, color $E
            ldy    #0                  ; sky palette offset (0-11)
:skyLoop    lda    StageThemes+4,x     ; sky color for this palette
            pha
            ; Compute SHR palette offset: (4+Y) * $20
            tya
            clc
            adc    #4                  ; palette number = 4+Y
            asl
            asl
            asl
            asl
            asl                        ; ×32 = palette offset
            sta    _stgOff
            pla
            ; Write to color 0
            phx
            ldx    _stgOff
            stal   SHR_PALETTES,x      ; color 0
            ; Write to color $4 (offset +$08)
            stal   SHR_PALETTES+$08,x  ; color $4
            ; Write to color $E (offset +$1C)
            stal   SHR_PALETTES+$1C,x  ; color $E
            ; Color 1 = black (sidebar)
            lda    #$0000
            stal   SHR_PALETTES+$02,x  ; color 1
            plx
            inx
            inx                        ; next sky color in theme data
            iny
            cpy    #12
            bcc    :skyLoop

            rts

_stgOff     ds     2
_chkLight   ds     2
_chkDark    ds     2
CurrentStage ds    2

; =====================================================================
; CompileSprites — compile all shapes using FTA's sprite compiler
;
; Create_Sprite requires its parameter table at DP offsets $00-$17.
; We use DP offsets $18-$23 for our own loop variables.
; =====================================================================

; Extra DP offsets for CompileSprites (outside sprite table $00-$17)
_FrmTblPtr  equ   $18    ; 3 bytes: 24-bit ptr to per-frame table
_ShpBase    equ   $1C    ; 4 bytes: base shape ADRL
_FrmCnt     equ   $20    ; 2 bytes: remaining frame count
_FrmIdx     equ   $22    ; 2 bytes: offset into per-frame table (×6)

CompileSprites
            lda    MyDirectPage
            tcd

            ; Store code bank for indirect long addressing later
            phk
            sep    #$20
            pla
            sta    _FrmTblPtr+2
            rep    #$20

            ; =========================================
            ; Damier — checkerboard blit routine
            ; =========================================
            ; Border $02 = before Damier compile
            sep    #$20
            lda    #$02
            jsr    SetBorder
            rep    #$20

            ldx    #0
:cpdam      lda    Damier_Tbl,x
            sta    $00,x
            inx
            inx
            cpx    #$18
            bne    :cpdam

            ; Border $03 = about to call Create_Sprite for Damier
            sep    #$20
            lda    #$03
            jsr    SetBorder
            rep    #$20

            lda    MyDirectPage
            jsr    Create_Sprite

            ; Border $0C = after Damier compile
            sep    #$20
            lda    #$0C
            jsr    SetBorder
            rep    #$20

            ; =========================================
            ; Mountain — 14 rows × 128 bytes, FDFD mode
            ; =========================================
            ldx    #0
:cpmtn      lda    Mountain_Tbl,x
            sta    $00,x
            inx
            inx
            cpx    #$18
            bne    :cpmtn

            lda    MyDirectPage
            jsr    Create_Sprite

            ; =========================================
            ; Man — 19 frames, all 48 rows × 16 bytes
            ; =========================================
            ldx    #0
:cpman      lda    Man_Tbl,x
            sta    $00,x
            inx
            inx
            cpx    #$18
            bne    :cpman

            lda    #19
            sta    _FrmCnt
:manloop    lda    MyDirectPage
            jsr    Create_Sprite
            clc
            lda    $04               ; _ShapeAdr (auto-advanced past data)
            adc    #4                ; skip next frame's 4-byte header
            sta    $04
            dec    _FrmCnt
            bne    :manloop

            ; =========================================
            ; Object shapes — common DP fields
            ; =========================================
            lda    #$FF00
            sta    $08               ; _MskAdr = $FFFF00 (auto-mask)
            lda    #$00FF
            sta    $0A
            lda    #$FFFF
            sta    $12               ; _Lgn = dynamic
            sta    $14               ; _Col = dynamic
            stz    $16               ; _Pixel = 0
            lda    #40
            sta    $0C               ; _TblNb: explosions keep shape 40
                                     ; (24-39, 62-69, 78-91 were tree/rock/bush)

            ; --- ROUT0 group: Explo, Tir, Ombre ---
            stz    $00
            sep    #$20
            lda    #^ROUT0
            sta    $02
            stz    $03
            rep    #$20

            ; (Tree: now a scenery sprite file, built per level by LoadSets)

            lda    #Tbl_Explo
            sta    _FrmTblPtr
            lda    #Explo_Shape
            sta    _ShpBase
            sep    #$20
            lda    #^Explo_Shape
            sta    _ShpBase+2
            stz    _ShpBase+3
            rep    #$20
            lda    #Nb_Explo
            sta    _FrmCnt
            jsr    CompileOneType

            lda    #Tbl_Tir
            sta    _FrmTblPtr
            lda    #Tir_Shape
            sta    _ShpBase
            sep    #$20
            lda    #^Tir_Shape
            sta    _ShpBase+2
            stz    _ShpBase+3
            rep    #$20
            lda    #Nb_Tir
            sta    _FrmCnt
            jsr    CompileOneType

            ; (Pierre: now a scenery sprite file, built per level by LoadSets)

            lda    #70
            sta    $0C               ; shadow keeps shapes 70-77
            lda    #Tbl_Ombre
            sta    _FrmTblPtr
            lda    #Ombre_Shape
            sta    _ShpBase
            sep    #$20
            lda    #^Ombre_Shape
            sta    _ShpBase+2
            stz    _ShpBase+3
            rep    #$20
            lda    #Nb_Ombre
            sta    _FrmCnt
            jsr    CompileOneType

            ; (ROUT1, bank $4A, is free: Buisson is now a scenery sprite
            ; file, built per level by LoadSets)

            ; Ship, robot and trident are no longer built here: enemy
            ; sprites are per level (LoadSets, enemy slots 320-447).
            ; TirAnim was never drawn (enemy bullets use Fire) and is gone.

            ; --- ROUT3 group: dragon Face (Der was never drawn: gone) ---
            lda    #FACE_BASE
            sta    $0C               ; shapes after the 4 enemy slots
            stz    $00
            sep    #$20
            lda    #^ROUT3
            sta    $02
            stz    $03
            rep    #$20

            lda    #Tbl_Face
            sta    _FrmTblPtr
            lda    #Face_Shape
            sta    _ShpBase
            sep    #$20
            lda    #^Face_Shape
            sta    _ShpBase+2
            stz    _ShpBase+3
            rep    #$20
            lda    #Nb_Face
            sta    _FrmCnt
            jsr    CompileOneType

            ; --- ROUT4 group: dragon Mid + Back ---
            stz    $00
            sep    #$20
            lda    #^ROUT4
            sta    $02
            stz    $03
            rep    #$20

            lda    #Tbl_Mid
            sta    _FrmTblPtr
            lda    #Mid_Shape
            sta    _ShpBase
            sep    #$20
            lda    #^Mid_Shape
            sta    _ShpBase+2
            stz    _ShpBase+3
            rep    #$20
            lda    #Nb_Mid
            sta    _FrmCnt
            jsr    CompileOneType

            lda    #Tbl_Back
            sta    _FrmTblPtr
            lda    #Back_Shape
            sta    _ShpBase
            sep    #$20
            lda    #^Back_Shape
            sta    _ShpBase+2
            stz    _ShpBase+3
            rep    #$20
            lda    #Nb_Back
            sta    _FrmCnt
            jsr    CompileOneType

            ; --- ROUT5 ($4E0000): fireball, TABLE_ROUT entries 209-228 ---
            stz    $00
            sep    #$20
            lda    #^ROUT5
            sta    $02
            stz    $03
            rep    #$20
            lda    #Tbl_Fire
            sta    _FrmTblPtr
            lda    #Fire_Shape
            sta    _ShpBase
            sep    #$20
            lda    #^Fire_Shape
            sta    _ShpBase+2
            stz    _ShpBase+3
            rep    #$20
            lda    #Nb_Fire
            sta    _FrmCnt
            jsr    CompileOneType

            ; Restore DP
            lda    #0
            tcd
            rts

; ---------------------------------------------------------------------
; CompileOneType — compile all frames of one shape type
;   Reads per-frame table via [_FrmTblPtr],Y (offset, NbLgn, NbCol)
;   Adds offset to _ShpBase for _ShapeAdr
;   _RoutAdr and _TblNb auto-advance via Create_Sprite
; ---------------------------------------------------------------------
CompileOneType
            stz    _FrmIdx
:cotLoop    ldy    _FrmIdx
            ; _ShapeAdr = _ShpBase + offset
            lda    [_FrmTblPtr],y
            clc
            adc    _ShpBase
            sta    $04               ; _ShapeAdr low word
            lda    _ShpBase+2
            adc    #0
            sta    $06               ; _ShapeAdr bank
            ; _NbLgn
            iny
            iny
            lda    [_FrmTblPtr],y
            sta    $0E
            ; _NbCol
            iny
            iny
            lda    [_FrmTblPtr],y
            sta    $10
            ; Advance frame index by 6 (3 words per entry)
            lda    _FrmIdx
            clc
            adc    #6
            sta    _FrmIdx
            ; Record this shape's width (bytes) for collision boxes:
            ; Shape_Largeur[_TblNb] = _NbCol
            ldx    $0C
            sep    #$20
            lda    $10
            sta    Shape_Largeur,x
            lda    $0E
            sta    Shape_Hauteur,x   ; height (rows) = frame row count
            rep    #$20
            ; Compile this frame
            lda    MyDirectPage
            jsr    Create_Sprite
            dec    _FrmCnt
            bne    :cotLoop
            rts


; =====================================================================
; LoadSets — load and build the level's sprite sets (docs/sprites.md):
; its enemy set (4 enemy slots), then its scenery set (4 scenery slots).
; EsetOff / SsetOff = offset of the level's set table (0 = the default
; set). A table: count (1-4), then one GS/OS path per slot (word length +
; chars), padded with zeros to ESET_MAX bytes. A set that is the one
; already loaded is skipped. A slot whose file is missing or bad draws
; explosions (harmless).
; The files all load into SPR_BUF: a file is only needed while its slot is
; built, so the scenery set reuses the enemy set's buffers.
; =====================================================================
LoadSets
            rep    #$30
            stz    _lsKind          ; 0: enemies
            jsr    LoadSet
            lda    #2
            sta    _lsKind          ; 2: scenery
            jsr    LoadSet
            rts

LoadSet
            rep    #$30
            ldx    _lsKind
            lda    SetFirst,x
            sta    _lsFirst         ; first slot (x2) in the Eslot* tables
            lda    SetBase,x
            sta    _lsBase          ; this kind's offset in DefaultSets/LoadedSets
            lda    EsetOff,x        ; EsetOff or SsetOff
            tax
            ldy    #0
            txa
            beq    :lesDef
:lesCpL     ldal   LEVEL_BASE,x
            sta    WantSet,y
            inx
            inx
            iny
            iny
            cpy    #ESET_MAX
            bcc    :lesCpL
            bra    :lesCmp
:lesDef     ldx    _lsBase
:lesDefL    lda    DefaultSets,x
            sta    WantSet,y
            inx
            inx
            iny
            iny
            cpy    #ESET_MAX
            bcc    :lesDefL
:lesCmp     ldy    #0
            ldx    _lsBase
:lesCmpL    lda    WantSet,y
            cmp    LoadedSets,x
            bne    :lesLoad
            inx
            inx
            iny
            iny
            cpy    #ESET_MAX
            bcc    :lesCmpL
            rts                     ; already loaded

:lesLoad    ; every slot starts empty (explosion sprites: safe to draw)
            stz    _lesSlot
:lesClr     lda    _lesSlot
            clc
            adc    _lsFirst
            tax
            jsr    EslotFallback
            lda    _lesSlot
            inc
            inc
            sta    _lesSlot
            cmp    #ESLOT_COUNT*2
            bcc    :lesClr

            lda    WantSet
            and    #$00FF
            cmp    #ESLOT_COUNT+1
            bcc    :lesCntOk
            lda    #ESLOT_COUNT
:lesCntOk   sta    _lesCount
            lda    #1
            sta    _lesPos          ; first path in WantSet
            stz    _lesSlot
:lesSlotL   lda    _lesSlot
            lsr
            cmp    _lesCount
            BCSL   :lesDone
            lda    _lesSlot
            clc
            adc    _lsFirst
            sta    _lesIdx          ; this slot's index (x2) in the Eslot* tables
            ; load the file: path at WantSet+_lesPos, into its SPR_BUF quarter
            lda    #WantSet
            clc
            adc    _lesPos
            sta    LF_Path
            phk
            phk
            pla
            and    #$00FF
            sta    LF_Path+2
            ldx    _lesIdx
            lda    EslotBuf,x
            sta    _lesBuf
            sta    LF_DestAddr
            lda    #^SPR_BUF
            sta    LF_DestAddr+2
            lda    #$FFFF
            sta    FileIdx          ; not an AssetTbl file
            ldy    _lesPos
            lda    WantSet,y        ; path length
            clc
            adc    #2
            adc    _lesPos
            sta    _lesPos          ; next path
            jsr    LoadOneFile
            lda    LoadSuccess
            BEQL   :lesNext
            ldx    _lesBuf
            ldal   SPR_BUF,x        ; 'SP'
            cmp    #$5053
            BNEL   :lesNext
            ldal   SPR_BUF+3,x      ; frame count
            and    #$00FF
            BEQL   :lesNext
            cmp    #ESLOT_FRAMES+1
            BCSL   :lesNext
            sta    _lesN
            lda    _lesIdx
            cmp    #ESLOT_COUNT*2   ; scenery slots (index 8+) hold 16
            bcc    :lesNOk
            lda    _lesN
            cmp    #SSLOT_FRAMES+1
            BCSL   :lesNext
:lesNOk
            ldal   SPR_BUF+8,x      ; data offset
            sta    _lesData
            ; ShapeInfo: base (fixed), anim<<8 | depths, speed
            ldx    _lesIdx
            ldy    EslotSI,x
            ldx    _lesBuf
            ldal   SPR_BUF+4,x      ; depths (lo), anim frames (hi)
            sta    ShapeInfo+2,y
            ldal   SPR_BUF+6,x      ; anim speed (lo), flags (hi)
            pha
            and    #$00FF
            sta    ShapeInfo+4,y
            ldx    _lesIdx
            lda    EslotBaseT,x
            sta    ShapeInfo,y
            ldy    EslotOF,x
            pla
            xba
            and    #$00FF
            sta    ObjFlags,y
            ; build the sprites
            phd
            lda    MyDirectPage
            tcd
            lda    #$FF00
            sta    $08               ; _MskAdr = $FFFF00 (auto-mask)
            lda    #$00FF
            sta    $0A
            lda    #$FFFF
            sta    $12               ; _Lgn = dynamic
            sta    $14               ; _Col = dynamic
            stz    $16               ; _Pixel = 0
            ldx    _lesIdx
            lda    EslotRout,x
            sta    $00               ; _RoutAdr
            lda    EslotRoutB,x
            sta    $02
            lda    EslotBaseT,x
            sta    $0C               ; _TblNb
            lda    _lesBuf
            clc
            adc    #12
            sta    _FrmTblPtr        ; frame table: 3 words per frame
            sep    #$20
            lda    #^SPR_BUF
            sta    _FrmTblPtr+2
            rep    #$20
            lda    _lesBuf
            clc
            adc    _lesData
            sta    _ShpBase          ; pixel data
            lda    #^SPR_BUF
            sta    _ShpBase+2
            lda    _lesN
            sta    _FrmCnt
            jsr    CompileOneType
            lda    $00
            ldx    _lesIdx
            sta    EslotEnd,x       ; where its code ended (test probe)
            pld
            ; did it fit its 32 KB? (a lower slot must end below $8000; an
            ; upper one must not wrap past $FFFF into the lower slot)
            ldy    EslotRout,x
            bne    :lesUpper
            cmp    #$8000
            bcc    :lesNext
            jsr    EslotFallback    ; too big: explosions instead
            bra    :lesNext
:lesUpper   cmp    #$8000
            bcs    :lesNext
            jsr    EslotFallback    ; wrapped: this slot and the one below
            ldx    _lesIdx
            dex
            dex
            jsr    EslotFallback
:lesNext    lda    _lesSlot
            inc
            inc
            sta    _lesSlot
            brl    :lesSlotL
:lesDone    ldy    #0
            ldx    _lsBase
:lesSave    lda    WantSet,y
            sta    LoadedSets,x
            inx
            inx
            iny
            iny
            cpy    #ESET_MAX
            bcc    :lesSave
            rts

; EslotFallback — X = slot index x2 (0-7 enemy, 8-15 scenery): draw
; explosions, harmless (not solid, not shootable) until a file fills it
EslotFallback
            ldy    EslotSI,x
            lda    #40              ; explosion shapes
            sta    ShapeInfo,y
            lda    #11
            sta    ShapeInfo+2,y
            lda    #0
            sta    ShapeInfo+4,y
            sta    EslotEnd,x
            ldy    EslotOF,x
            sta    ObjFlags,y
            rts

; per slot (enemy slots 0-3, then scenery slots 0-3): ShapeInfo offset,
; ObjFlags offset, first shape number, compiled code address, load
; buffer offset in SPR_BUF
EslotSI     da     5*6,6*6,7*6,12*6,0*6,1*6,2*6,13*6
EslotOF     da     5*2,6*2,7*2,12*2,0*2,1*2,2*2,13*2
EslotBaseT  da     ESLOT_BASE,ESLOT_BASE+32,ESLOT_BASE+64,ESLOT_BASE+96
            da     SSLOT_BASE,SSLOT_BASE+16,SSLOT_BASE+32,SSLOT_BASE+48
EslotRout   da     $0000,$8000,$0000,$8000,$0000,$8000,$0000,$8000
EslotRoutB  da     ^ROUT2,^ROUT2,^ESLOT_ROUT23,^ESLOT_ROUT23
            da     ^SSLOT_ROUT01,^SSLOT_ROUT01,^SSLOT_ROUT23,^SSLOT_ROUT23
EslotBuf    da     0,SPR_SLOT_SIZE,SPR_SLOT_SIZE*2,SPR_SLOT_SIZE*3
            da     0,SPR_SLOT_SIZE,SPR_SLOT_SIZE*2,SPR_SLOT_SIZE*3
EslotEnd    ds     ESLOT_COUNT*4    ; low word of each slot's code end
; per kind (0 enemies, 2 scenery): first slot x2, offset in the set arrays
SetFirst    da     0,ESLOT_COUNT*2
SetBase     da     0,ESET_MAX

; Without a level set: the original three enemies...
DefaultSets dfb    3
            da     12
            asc    'SPR/SHIP.SPR'
            da     13
            asc    'SPR/ROBOT.SPR'
            da     15
            asc    'SPR/TRIDENT.SPR'
            ds     17               ; pad to ESET_MAX (64 - 1 - 14 - 15 - 17)
; ...and the original scenery (natures 0, 1, 2)
            dfb    3
            da     12
            asc    'SPR/TREE.SPR'
            da     12
            asc    'SPR/ROCK.SPR'
            da     12
            asc    'SPR/BUSH.SPR'
            ds     21               ; pad to ESET_MAX (64 - 1 - 3 x 14)
WantSet     ds     ESET_MAX
LoadedSets  ds     ESET_MAX*2
EsetOff     ds     2                ; enemy set table offset (must precede SsetOff)
SsetOff     ds     2                ; scenery set table offset
_lsKind     ds     2
_lsFirst    ds     2
_lsBase     ds     2
_lesIdx     ds     2
_lesSlot    ds     2
_lesCount   ds     2
_lesPos     ds     2
_lesBuf     ds     2
_lesN       ds     2
_lesData    ds     2


; =====================================================================
; LoadAssets — walk AssetTbl, load each file, draw indicator block.
; =====================================================================
LoadAssets
            stz    FileIdx
            stz    LoadCount
            ldy    #0
:loop
            lda    AssetTbl+0,y
            ora    AssetTbl+2,y
            beq    :done
            lda    AssetTbl+0,y
            sta    LF_DestAddr+0
            lda    AssetTbl+2,y
            sta    LF_DestAddr+2
            lda    AssetTbl+4,y
            sta    LF_Path+0
            lda    AssetTbl+6,y
            sta    LF_Path+2
            phy
            jsr    LoadOneFile
            jsr    DrawFileBlock
            lda    FileIdx          ; the font is first: show the credits
            bne    :laNext          ; while the rest loads
            jsr    FontCheck
            jsr    DrawCredits
:laNext     ply
            inc    FileIdx
            tya
            clc
            adc    #8
            tay
            bra    :loop
:done       rts

;
; DrawCredits — the loading screen's credits (load palette: 9 yellow,
; F white). Needs FONT.BIN (DrawText draws nothing without it). DrawText
; draws into the shadow buffer (bank $01), which still holds whatever was
; in memory: clear it first (shadowing is on, so the screen clears too).
; Then shadowing goes off until the game starts: the rest of the loading
; (ENTER, CompileSprites) uses bank $01 as work space, which would
; scribble over the credits.
DrawCredits
            lda    #0
            ldx    #0
:dcClr      stal   $012000,x
            inx
            inx
            cpx    #$7D00
            bcc    :dcClr
            ldx    #0
:dcLine     lda    CreditTbl,x      ; colour (0 = end)
            beq    :dcDone
            sta    _txCol
            lda    CreditTbl+4,x
            tay                     ; string
            lda    CreditTbl+2,x    ; screen offset
            phx
            stz    _txErase
            tax
            jsr    DrawText
            plx
            txa
            clc
            adc    #6
            tax
            bra    :dcLine
:dcDone     sep    #$20
            ldal   SHADOW_REG
            ora    #$08             ; SHR shadowing off while loading
            stal   SHADOW_REG
            rep    #$20
            rts

; colour, screen offset (row*160 + centring column), string
CRED        mac
            da     ]1,]2*160+80-]3-]3,]4  ; Merlin evaluates left to right: row*160 + (160 - chars*4)/2
            <<<
CreditTbl   CRED   $9999;30;16;_crTitle
            CRED   $FFFF;37;17;_crBy
            CRED   $FFFF;48;21;_crSega
            CRED   $FFFF;55;26;_crDev
            CRED   $FFFF;62;31;_crFTA
            da     0
_crTitle    asc    'SPACE HARRIER GS',00
_crBy       asc    'BY YOSHI SUGAWARA',00
_crSega     asc    'ORIGINAL GAME BY SEGA',00
_crDev      asc    'DEVELOPED WITH CLAUDE CODE',00
_crFTA      asc    'ORIGINAL GRAPHICS ENGINE BY FTA',00

; =====================================================================
; LoadOneFile — open, read to fixed address, close.
; =====================================================================
LoadOneFile
            stz    LoadSuccess
            lda    LF_Path+0
            sta    _opPath+0
            lda    LF_Path+2
            sta    _opPath+2
            _OpenGS _opRec
            bcc    :opened
            brl    :exit
:opened
            lda    _opRefNum
            sta    _eofRefNum
            sta    _rdRefNum
            sta    _clRefNum
            _GetEOFGS _eofRec
            bcc    :gotEOF
            brl    :closeExit
:gotEOF
            lda    LF_DestAddr+0
            sta    _rdBuffer
            lda    LF_DestAddr+2
            sta    _rdBuffer+2
            lda    _eofEOF
            sta    _rdReqCount
            lda    _eofEOF+2
            sta    _rdReqCount+2
            _ReadGS _rdRec
            bcc    :readOK
            brl    :closeExit
:readOK
            _CloseGS _clRec
            lda    FileIdx
            bmi    :noPtr            ; not an AssetTbl file (enemy sprites)
            asl
            asl
            tax
            lda    LF_DestAddr+0
            sta    AssetPtrs,x
            lda    LF_DestAddr+2
            sta    AssetPtrs+2,x
:noPtr      lda    #1
            sta    LoadSuccess
            inc    LoadCount
            rts
:closeExit  _CloseGS _clRec
:exit       rts

; =====================================================================
; DrawFileBlock — 8x8 green/red indicator at top of screen.
; =====================================================================
DrawFileBlock
            lda    LoadSuccess
            bne    :green
            lda    #$2222
            bra    :setc
:green      lda    #$1111
:setc       sta    _bcolor
            lda    FileIdx
            asl
            asl
            asl
            sta    _bbase
            ldy    #8
:row
            lda    _bbase
            tax
            lda    _bcolor
            stal   SHR_SCREEN,x
            inx
            inx
            stal   SHR_SCREEN,x
            inx
            inx
            stal   SHR_SCREEN,x
            inx
            inx
            stal   SHR_SCREEN,x
            lda    _bbase
            clc
            adc    #160
            sta    _bbase
            dey
            bne    :row
            rts

; =====================================================================
; ClaimMemory — allocate memory from GS/OS so we don't trash OS structures
;
; Uses NewHandle with attrFixed+attrAddr+attrLocked to claim specific
; address ranges before loading assets or compiling sprites into them.
; =====================================================================
ClaimMemory
            ; Allocate all game memory in banks $40-$57 (high banks, away from GS/OS)
            ; Single block: $400000-$57FFFF = 24 banks ($180000 bytes);
            ; banks $55-$57 hold the checkerboard code (BuildDamier),
            ; bank $51 holds the level's sprite files (SPR_BUF),
            ; bank $52 enemy slots 2-3's built sprites, $53-$54 scenery slots
            pha                        ; result space (handle hi)
            pha                        ; result space (handle lo)
            pea    $0018              ; size hi ($180000 = 24 × 64KB)
            pea    $0000              ; size lo
            lda    MyUserId
            pha                        ; user ID
            pea    $C040              ; attrFixed | attrAddr | attrLocked
            pea    $0040              ; location hi (bank $40)
            pea    $0000              ; location lo
            ldx    #$0902             ; NewHandle
            jsl    $E10000
            bcc    :ok1
            ; Allocation failed — halt (border won't show pre-SHR)
            brk    $01
:ok1        pla                        ; discard handle lo
            pla                        ; discard handle hi
            rts

; =====================================================================
; BuildDamier — generate one checkerboard routine per scroll frame from
; the IMAGE frames ENTER computed. FTA's compiled Damier_Rout reads every
; word from IMAGE (LDA abs,X; STA dp); these hold the words as immediate
; data and only load A when the value changes along the row:
;   TYA / TCD, RAMRD+RAMWRT on, then per row: [LDA #v] STA dp ... and
;   TDC / CLC / ADC #$A0 / TCD to the next row; DP 0, RAMRD+RAMWRT off, RTL.
; Called like Damier_Rout: Y = horizon row's screen address, 16-bit A/X/Y.
; Frame f's code goes in a 20 KB slot (DmrAddr); worst case is 19.6 KB.
; =====================================================================
DMR_SLOT    equ    $5000
BuildDamier
            rep    #$30
            phd
            lda    MyDirectPage
            tcd
            stz    _bdF
:bdFrame    lda    _bdF
            asl
            asl
            tax
            lda    DmrAddr,x        ; output pointer (dp $30-$32)
            sta    $30
            lda    DmrAddr+2,x
            sta    $32
            lda    _bdF
            asl
            tax
            lda    Table_Damier,x
            sta    _bdSrc           ; IMAGE offset of this frame
            ldy    #0               ; prologue
:bdPro      lda    DmrPro,y
            jsr    BdEmit8
            iny
            cpy    #DmrProEnd-DmrPro
            bcc    :bdPro
            stz    _bdRow
:bdRowL     stz    _bdHave          ; A unknown at the start of a row
            stz    _bdCol
:bdWord     ldx    _bdSrc
            ldal   IMAGE,x
            inx
            inx
            stx    _bdSrc
            ldx    _bdHave
            beq    :bdLoad
            cmp    _bdAcc
            beq    :bdStore
:bdLoad     sta    _bdAcc
            inc    _bdHave
            lda    #$A9             ; LDA #imm
            jsr    BdEmit8
            lda    _bdAcc
            jsr    BdEmit16
:bdStore    lda    #$85             ; STA dp
            jsr    BdEmit8
            lda    _bdCol
            jsr    BdEmit8
            lda    _bdCol
            clc
            adc    #2
            sta    _bdCol
            cmp    #128
            bcc    :bdWord
            inc    _bdRow
            lda    _bdRow
            cmp    #60
            bcs    :bdEnd
            ldy    #0               ; next row: DP += 160
:bdAdv      lda    DmrAdv,y
            jsr    BdEmit8
            iny
            cpy    #DmrAdvEnd-DmrAdv
            bcc    :bdAdv
            bra    :bdRowL
:bdEnd      ldy    #0               ; epilogue
:bdEpi      lda    DmrEpi,y
            jsr    BdEmit8
            iny
            cpy    #DmrEpiEnd-DmrEpi
            bcc    :bdEpi
            lda    _bdF
            inc
            sta    _bdF
            cmp    #8
            BCCL   :bdFrame
            pld
            rts

; BdEmit8 / BdEmit16 — write A's low byte / word at [$30] and advance
BdEmit8     sep    #$20
            sta    [$30]
            rep    #$20
            inc    $30
            rts
BdEmit16    sta    [$30]
            inc    $30
            inc    $30
            rts

DmrPro      hex    985B             ; TYA / TCD: DP = horizon row
            hex    AF68C0E1         ; LDAL $E1C068
            hex    093000           ; ORA #$30 (RAMRD + RAMWRT: DP writes go to bank $01)
            hex    8F68C0E1         ; STAL $E1C068
DmrProEnd
DmrAdv      hex    7B18              ; TDC / CLC
            hex    69A000            ; ADC #$A0
            hex    5B                ; TCD
DmrAdvEnd
DmrEpi      hex    A900005B          ; LDA #0 / TCD
            hex    AF68C0E1          ; LDAL $E1C068
            hex    29CFFF            ; AND #$FFCF
            hex    8F68C0E1          ; STAL $E1C068
            hex    6B                ; RTL
DmrEpiEnd
; (Merlin evaluates left to right, with no precedence: write the sums out)
DmrAddr     adrl   $550000,$555000,$55A000
            adrl   $560000,$565000,$56A000
            adrl   $570000,$575000
_bdF        ds     2
_bdSrc      ds     2
_bdRow      ds     2
_bdCol      ds     2
_bdHave     ds     2
_bdAcc      ds     2

; =====================================================================
; SHR_Init — enable Super Hi-Res, clear screen.
; =====================================================================
SHR_Init
            sep    #$20
            mx     %10
            ldal   SHADOW_REG
            and    #$F7            ; clear bit 3: enable SHR shadowing
            stal   SHADOW_REG
            lda    #$C1
            stal   NEW_VIDEO_REG
            rep    #$20
            mx     %00
            lda    #0
            ldx    #0
:scb        stal   SHR_SCB,x
            inx
            inx
            cpx    #200
            bcc    :scb
            ldx    #0
:clr        stal   SHR_SCREEN,x
            inx
            inx
            cpx    #$7D00
            bcc    :clr
            rts

; =====================================================================
; SHR_Off — disable Super Hi-Res before quitting.
; =====================================================================
SHR_Off
            sep    #$20
            mx     %10
            lda    #$00
            stal   NEW_VIDEO_REG
            ldal   SHADOW_REG
            ora    #$08
            stal   SHADOW_REG
            rep    #$20
            mx     %00
            rts

; =====================================================================
; FTA Compiled Sprite Engine (ported from CREATE.SPRITE.S)
; =====================================================================
            PUT    Create.Sprite
            PUT    Checkerboard

; =====================================================================
; Music (docs/music.md): MUSIC.NTP, a NinjaTracker+ song, is optional.
; LoadMusic reads it into a locked handle anywhere in memory and starts it
; looping; the player runs from the sound chip's interrupt (oscillator 31).
; Every player call is a JSL with 16-bit registers, and the player can
; return with 8-bit ones, hence the REP after each.
; =====================================================================
LoadMusic   stz    MusicOn
            lda    #$FFFF
            sta    CurSong
            lda    #_pMUSIC
            sta    _opPath
            lda    #^_pMUSIC
            sta    _opPath+2
            jsr    LoadToHandle
            bcs    :lmRts             ; no MUSIC.NTP: silence (until a level song)
            lda    _lthAddr
            sta    SongAddr
            lda    _lthAddr+2
            sta    SongAddr+2
            ldx    _lthAddr           ; X/Y = song address
            ldy    _lthAddr+2
            lda    #0                 ; 2 oscillators per track
            jsl    NinjaTrackerPlus   ; NTPprepare
            rep    #$30
            bcs    :lmBad
            lda    #1                 ; prepared; StartMusic plays it when
            sta    MusicOn            ; the level starts
            stz    CurSong
:lmRts      rts
:lmBad      stz    SongAddr           ; not an NTP song: forget it
            stz    SongAddr+2
            rts

; LoadToHandle — read the file at _opPath into a new locked handle, out of
; banks $00/$01/$E0/$E1 (the game draws into bank $01). Out: carry clear
; and _lthAddr = its address, or carry set (no file, no memory, read error).
LoadToHandle
            _OpenGS _opRec
            bcc    :lhOpen
            rts
:lhOpen     lda    _opRefNum
            sta    _eofRefNum
            sta    _rdRefNum
            sta    _clRefNum
            _GetEOFGS _eofRec
            bcc    :lhEof
            brl    :lhClose
:lhEof      pha                       ; result space
            pha
            lda    _eofEOFhi
            pha
            lda    _eofEOF
            pha
            lda    MyUserId
            pha
            pea    $C008              ; locked + fixed + not in special memory
            pea    $0000
            pea    $0000
            _NewHandle
            bcc    :lhMem
            pla
            pla
            brl    :lhClose
:lhMem      pla
            sta    _lthH
            pla
            sta    _lthH+2
            phd
            lda    MyDirectPage
            tcd
            lda    _lthH              ; dereference
            sta    $30
            lda    _lthH+2
            sta    $32
            ldy    #2
            lda    [$30],y
            sta    _rdBuffer+2
            sta    _lthAddr+2
            lda    [$30]
            sta    _rdBuffer
            sta    _lthAddr
            pld
            lda    _eofEOF
            sta    _rdReqCount
            lda    _eofEOFhi
            sta    _rdReqCtHi
            _ReadGS _rdRec
            bcs    :lhFree
            _CloseGS _clRec
            clc
            rts
:lhFree     _CloseGS _clRec
            lda    _lthH+2
            pha
            lda    _lthH
            pha
            _DisposeHandle
            sec
            rts
:lhClose    _CloseGS _clRec
            sec
            rts

; LoadSongs — at level start: load every song the level's MUSIC events name
; (GS/OS path in the event, docs/level-format.md) and write its slot (1..)
; into the event, so switching songs never waits for the disk. Once.
LoadSongs   lda    SongsDone
            beq    :lsgGo
            rts
:lsgGo      inc    SongsDone
            lda    LevelActive
            bne    :lsgOk
            rts
:lsgOk      lda    #1
            sta    _sgNext
            lda    LevelFirst
            sta    _sgEvt
:lsgLoop    ldx    _sgEvt
            ldal   LEVEL_BASE+2,x   ; op
            and    #$00FF
            cmp    #LOP_END
            beq    :lsgDone
            cmp    #LOP_LOOP
            beq    :lsgDone
            cmp    #LOP_MUSIC
            bne    :lsgNext
            ldal   LEVEL_BASE+6,x   ; path length (0 = main, slot 0)
            beq    :lsgNext
            lda    _sgNext
            cmp    #SONG_MAX
            bcs    :lsgNext         ; too many: the event stays $FF (ignored)
            lda    #LEVEL_BASE      ; the path: LEVEL_BASE + event + 6
            clc
            adc    _sgEvt
            adc    #6
            sta    _opPath
            lda    #^LEVEL_BASE
            sta    _opPath+2
            jsr    LoadToHandle
            bcs    :lsgNext         ; missing song: the event stays $FF
            lda    _sgNext
            asl
            asl
            tay
            lda    _lthAddr
            sta    SongAddr,y
            lda    _lthAddr+2
            sta    SongAddr+2,y
            sep    #$20
            lda    _sgNext
            ldx    _sgEvt
            stal   LEVEL_BASE+4,x   ; this event plays slot _sgNext
            rep    #$20
            inc    _sgNext
:lsgNext    ldx    _sgEvt
            ldal   LEVEL_BASE+3,x   ; event length
            and    #$00FF
            beq    :lsgDone
            clc
            adc    _sgEvt
            sta    _sgEvt
            bra    :lsgLoop
:lsgDone    rts

; StartMusic — the level start: play the main song (MUSIC.NTP)
StartMusic  lda    #0
            ; fall through

; PlaySong — A = song slot (0 = MUSIC.NTP, 1.. the level's songs; $FF or
; an empty slot: ignored). Switches songs (NTPstop, NTPprepare, NTPplay),
; or starts the prepared one; the song already playing carries on.
PlaySong    phb
            phk
            plb
            jsr    :pgGo
            plb
            rts
:pgGo       cmp    #SONG_MAX
            bcs    :pgRts
            sta    _sgSlot
            asl
            asl
            tax
            lda    SongAddr,x
            ora    SongAddr+2,x
            beq    :pgRts           ; no song in this slot
            lda    _sgSlot
            cmp    CurSong
            bne    :pgNew
            lda    MusicPlaying
            bne    :pgRts           ; already playing
            bra    :pgPlay
:pgNew      lda    MusicOn
            beq    :pgPrep
            jsr    SfxHalt
            jsl    NinjaTrackerPlus+6 ; NTPstop
            rep    #$30
            stz    MusicOn
            stz    MusicPlaying
:pgPrep     lda    _sgSlot
            asl
            asl
            tax
            lda    SongAddr+2,x
            tay
            lda    SongAddr,x
            tax
            lda    #0
            jsl    NinjaTrackerPlus   ; NTPprepare
            rep    #$30
            bcs    :pgFail
            lda    #1
            sta    MusicOn
            lda    _sgSlot
            sta    CurSong
:pgPlay     lda    #0                 ; loop the song
            jsl    NinjaTrackerPlus+3 ; NTPplay
            rep    #$30
            lda    #1
            sta    MusicPlaying
:pgRts      rts
:pgFail     lda    #$FFFF
            sta    CurSong
            rts

; StopMusic — stop the song, silence its oscillators, restore the interrupt
StopMusic   lda    MusicOn
            beq    :smDone
            jsr    SfxHalt
            jsl    NinjaTrackerPlus+6 ; NTPstop
            rep    #$30
            stz    MusicOn
            stz    MusicPlaying
:smDone     rts

SONG_MAX    equ    4                  ; MUSIC.NTP + 3 level songs (levelc MUSIC_MAX)
SongAddr    adrl   0,0,0,0            ; loaded songs (0 = none)
CurSong     da     $FFFF              ; slot prepared in the player ($FFFF = none)
SongBackAtBossKill da 0               ; a boss's song: back to main when it dies
SongsDone   da     0
_sgNext     da     0
_sgEvt      da     0
_sgSlot     da     0
_lthH       adrl   0
_lthAddr    adrl   0

; =====================================================================
; Sound effects (docs/sound.md): SFX.BIN from tools/sfx.py, optional,
; loaded at SFX_BASE (a locked handle at that address); PlaySfx streams a sound through the player's
; NTPstreamsound, so effects need the player's interrupt: a song must be
; playing (MusicOn). SFX_CH channels mix: see ChOsc / ChPage.
; =====================================================================
SFX_READY   equ    0                  ; IDs: tools/sfx.py NAMES
SFX_SHOT    equ    1
SFX_EXPLODE equ    2
SFX_HIT     equ    3
SFX_SCREAM  equ    4
SFX_DEFLECT equ    5
SFX_SIGHT   equ    6
SFX_GETREADY equ   7
SFX_CH      equ    3                  ; sounds at once (oscillators 22-30)
SFX_BASE    equ    $580000            ; SFX.BIN: banks $58-$5A (free on 8 MB)
SFX_BANKS   equ    3                  ; tools/sfx.py BANKS

LoadSfx     stz    SfxOn
            lda    #_pSFX
            sta    _opPath
            lda    #^_pSFX
            sta    _opPath+2
            _OpenGS _opRec
            bcc    :lsOpen
            rts                       ; no SFX.BIN: no effects
:lsOpen     lda    _opRefNum
            sta    _eofRefNum
            sta    _rdRefNum
            sta    _clRefNum
            _GetEOFGS _eofRec
            bcc    :lsEof
            brl    :lsClose
:lsEof      lda    _eofEOFhi          ; at most SFX_BANKS banks
            cmp    #SFX_BANKS
            bcc    :lsSize
            brl    :lsClose
:lsSize     pha                       ; result space
            pha
            lda    _eofEOFhi
            pha
            lda    _eofEOF
            pha
            lda    MyUserId
            pha
            pea    $C002              ; locked + fixed + at this address
            pea    ^SFX_BASE
            pea    $0000
            _NewHandle
            bcc    :lsMem
            pla
            pla
            brl    :lsClose
:lsMem      pla
            sta    _sfxH
            pla
            sta    _sfxH+2
            lda    #SFX_BASE          ; tools/sfx.py keeps each sound inside
            sta    _rdBuffer          ; one bank of the file, which starts a bank
            sta    SfxBase
            lda    #^SFX_BASE
            sta    _rdBuffer+2
            sta    SfxBase+2
            lda    _eofEOF
            sta    _rdReqCount
            lda    _eofEOFhi
            sta    _rdReqCtHi
            _ReadGS _rdRec
            bcs    :lsClose
            _CloseGS _clRec
            phd                       ; check the magic, keep the count
            lda    MyDirectPage
            tcd
            lda    SfxBase
            sta    $30
            lda    SfxBase+2
            sta    $32
            lda    [$30]
            cmp    #$4653             ; "SF"
            bne    :lsBad
            ldy    #2
            lda    [$30],y
            cmp    #$3158             ; "X1"
            bne    :lsBad
            ldy    #4
            lda    [$30],y
            sta    SfxCount
            lda    #1
            sta    SfxOn
:lsBad      pld
            rts
:lsClose    _CloseGS _clRec
            rts

; PlaySfx — A = sound ID. Does nothing without SFX.BIN, a song, or the sound.
PlaySfx     phb                       ; callers may have another data bank
            phk
            plb
            jsr    :psGo
            plb
            rts
:psEarly    rts
:psGo       ldx    SfxOn
            beq    :psEarly
            ldx    MusicOn
            beq    :psEarly
            cmp    SfxCount
            bcs    :psEarly
            sta    _sfxId
            phd
            tax
            lda    MyDirectPage
            tcd
            txa
            asl                       ; entry = 6 + ID * 10
            sta    $34
            asl
            asl
            clc
            adc    $34
            adc    #6
            tay
            lda    SfxBase
            sta    $30
            lda    SfxBase+2
            sta    $32
            iny                       ; length (hi word first: 0 = no sound)
            iny
            iny
            iny
            iny
            iny
            lda    [$30],y
            dey
            dey
            ora    [$30],y
            bne    :psHave
            brl    :psNone
:psHave     lda    [$30],y
            sta    _sfxLen
            iny
            iny
            lda    [$30],y
            sta    _sfxLen+2
            iny
            iny
            lda    [$30],y            ; freq
            sta    _sfxFreq
            tya                       ; back to the offset
            sec
            sbc    #8
            tay
            lda    [$30],y            ; pointer = base + offset
            clc
            adc    SfxBase
            sta    _sfxPtr
            iny
            iny
            lda    [$30],y
            adc    SfxBase+2
            sta    _sfxPtr+2
            pld
            ; Up to SFX_CH sounds at once: take a free channel, else the one
            ; playing the least important sound, unless it is more important
            ; than this one (SfxPri)
            pha
            pha
            _GetTick
            pla
            sta    _sfxNow
            pla
            ldx    _sfxId
            lda    SfxPri,x
            and    #$00FF
            sta    _sfxP
            lda    #$FFFF
            sta    _sfxLowP
            ldx    #0               ; channel * 2
:chLoop     lda    ChEnd,x          ; ended? (end - now <= 0, or stale)
            sec
            sbc    _sfxNow
            bmi    :chTake
            beq    :chTake
            cmp    #$4000
            bcs    :chTake
            lda    ChPri,x
            cmp    _sfxLowP
            bcs    :chNext
            sta    _sfxLowP
            stx    _sfxLowCh
:chNext     inx
            inx
            cpx    #SFX_CH*2
            bcc    :chLoop
            lda    _sfxP
            cmp    _sfxLowP
            bcc    :psDone2         ; all busy with more important sounds
            ldx    _sfxLowCh
:chTake     lda    _sfxP
            sta    ChPri,x
            lda    _sfxLen          ; ends in about len / 228 ticks
            xba
            and    #$00FF           ; len / 256
            sta    _sfxP
            lda    _sfxLen
            lsr
            lsr
            lsr
            xba
            and    #$00FF           ; + len / 2048
            clc
            adc    _sfxP
            adc    _sfxNow
            sta    ChEnd,x
            sep    #$20
            lda    ChOsc,x          ; this channel's oscillators and buffer
            sta    _sfxOsc
            lda    ChPage,x
            sta    _sfxPage
            rep    #$20
            ldx    #_sfxReq
            ldy    #^_sfxReq
            jsl    NinjaTrackerPlus+24 ; NTPstreamsound
            rep    #$30
            rts
:psNone     pld
:psDone
:psDone2    rts

; SfxHalt — call before NTPstop. NTPstop halts only the song's oscillators
; and then puts the system's sound interrupt handler back. An effect still
; streaming (oscillators 22-30) kept looping its last 512-byte buffer (the
; stuck, repeating sound when the boss music switched back to the main
; song) and its next interrupt reached the system handler: an unclaimed
; sound interrupt on a real IIgs. This halts the effect oscillators and the
; player's timer (31), with interrupts off, and drains any pending DOC
; interrupt, so nothing is left to fire once NTPstop re-enables them.
SfxHalt     php
            phb
            phk
            plb
            sei
            sep    #$30
:shBusy     ldal   $E1C03C            ; wait for the sound GLU
            bmi    :shBusy
            ldal   $E100CA            ; DOC registers, no auto-increment
            stal   $E1C03C
            ldx    #22
:shOsc      txa
            clc
            adc    #$A0               ; mode register
            stal   $E1C03E
            lda    #3                 ; halted, one-shot, no interrupt
            stal   $E1C03D
            inx
            cpx    #32
            bcc    :shOsc
            ldx    #32                ; drain pending interrupts
:shDrain    ldal   $E1C03C
            bmi    :shDrain
            lda    #$E0               ; oscillator interrupt register
            stal   $E1C03E
            ldal   $E1C03D            ; (DOC reads arrive one read late)
            ldal   $E1C03D
            bmi    :shDone            ; bit 7 set: nothing pending
            dex
            bne    :shDrain
:shDone     rep    #$30
            stz    ChEnd              ; every effect channel is free
            stz    ChEnd+2
            stz    ChEnd+4
            plb
            plp
            rts

; Priority per sound ID: the level-start voice and the player's death are
; never cut off by shots; explosions and hits beat shots and deflections
SfxPri      db     3,1,2,2,3,1,2,3  ; ready shot explode hit scream deflect
                                    ; sight getready
_sfxId      da     0
_sfxNow     da     0
_sfxP       da     0
_sfxLowP    da     0
_sfxLowCh   da     0
; Per channel (word index): oscillators 22-24, 25-27, 28-30 (the first one
; drives the stream, the other two play it left and right) and stream
; buffers $FA00, $FC00, $FE00 in sound RAM
ChOsc       da     22,25,28
ChPage      da     $FA,$FC,$FE
ChPri       da     0,0,0
ChEnd       da     0,0,0            ; GetTick when the sound ends

; NTPstreamsound request (NTP.Player.s "streamsound")
_sfxReq
_sfxPtr     adrl   0                  ; sample address
_sfxLen     adrl   0                  ; length
_sfxFreq    da     0                  ; DOC frequency
_sfxPage    db     0                  ; 512-byte stream buffer page in sound RAM
_sfxOsc     db     0                  ; streaming oscillator; the next 2 play
            db     2                  ; playing oscillators
            db     $FF,$00            ; volume, channel (left)
            db     $FF,$10            ; volume, channel (right)

SfxOn       da     0
SfxCount    da     0
SfxBase     adrl   0
_sfxH       adrl   0
_pSFX       da     7
            asc    'SFX.BIN'

MusicOn     da     0                  ; song loaded and prepared
MusicPlaying da    0                  ; StartMusic has run
_pMUSIC     da     9
            asc    'MUSIC.NTP'

; =====================================================================
; GS/OS inline parameter records
; =====================================================================
_opRec
_opPCount   da     2
_opRefNum   da     0
_opPath     adrl   0

_clRec
_clPCount   da     1
_clRefNum   da     0

_eofRec
_eofPCount  da     2
_eofRefNum  da     0
_eofEOF     da     0
_eofEOFhi   da     0

_rdRec
_rdPCount   da     4
_rdRefNum   da     0
_rdBuffer   adrl   0
_rdReqCount da     0
_rdReqCtHi  da     0
_rdXferCount da    0
_rdXferCtHi da     0

; =====================================================================
; Compiled sprite parameter tables
; =====================================================================

; Damier_Tbl — checkerboard blit routine (compiled as "decor" sprite)
; Uses $FEFE00 mask mode: emits LDA abs,X to read from IMAGE buffer
Damier_Tbl  adrl   Damier_Rout        ; $00: output addr
            adrl   $0                 ; $04: shape data (not used for decor)
            adrl   $FEFE00            ; $08: Restore_Dec mode
            da     0                  ; $0C: TblNb (entry 0, not in TABLE_ROUT)
            da     $3C               ; $0E: NbLgn = 60 rows
            da     $80               ; $10: NbCol = 128 bytes (full width)
            da     $FFFF             ; $12: Lgn = dynamic
            da     $FFFF             ; $14: Col = dynamic
            da     $00               ; $16: Pixel_Shape = 0

; Table_Damier — offsets for 8 horizontal scroll positions
; Each frame in IMAGE is $1E00 bytes apart
Table_Damier
]_A         =      0
            lup    8
            da     _LONGUEUR*]_A
]_A         =      ]_A+1
            --^

; Mountain_Tbl — mountain blit routine (compiled as decor, $FDFD mode)
; MOUNT data: 14 rows × 256-byte stride, 2 frames for pixel scroll
Mountain_Tbl
            adrl   Mountain_Rout      ; $00: output addr
            adrl   $0                 ; $04: shape data (not used for decor)
            adrl   $FDFD00            ; $08: Mountain special mode
            da     0                  ; $0C: TblNb = 0 (not in TABLE_ROUT)
            da     $0E               ; $0E: NbLgn = 14 rows
            da     $80               ; $10: NbCol = 128 bytes (full width)
            da     $FFFF             ; $12: Lgn = dynamic
            da     $FFFF             ; $14: Col = dynamic
            da     $00               ; $16: Pixel_Shape = 0

; =====================================================================
; Man_Tbl — Harrier sprite parameter table
; Compiled into TABLE_ROUT entries 1-19.
; Each frame has a 4-byte header in SHAPE.RUN that gets skipped.
; =====================================================================
Man_Tbl
Man_RoutAdr adrl   Man_Rout         ; $00: output addr for compiled code
Man_ShpAdr  adrl   $41B004          ; $04: SHAPE.RUN data + skip header
            adrl   $FFFF00          ; $08: auto-mask
            da     1                ; $0C: TblNb (TABLE_ROUT index)
            da     $30              ; $0E: Nb_Lgn (48 bytes per shape row)
            da     $10              ; $10: Nb_Col (16 bytes = 32 pixels)
            da     $FFFF            ; $12: Lgn (dynamic)
            da     $FFFF            ; $14: Col (dynamic)
            da     $00              ; $16: Pixel_Shape

; =====================================================================
; Per-frame shape tables (from FTA's SPACE.S)
; Each entry: DA offset, NbLgn, NbCol (3 words = 6 bytes)
;   offset = byte offset from shape base address
;   NbLgn  = height in rows
;   NbCol  = width in bytes (2 pixels per byte in SHR 4bpp)
; =====================================================================

Tbl_Tree
            da     $0000,$79,$20
            da     $0F30,$50,$16
            da     $1620,$3C,$10
            da     $19F0,$30,$0C
            da     $1C40,$28,$0A
            da     $1DE0,$21,$0A
            da     $1F30,$1D,$08
            da     $2020,$19,$08
            da     $20F0,$17,$06
            da     $2180,$14,$06
            da     $2200,$13,$06
            da     $2278,$11,$06
            da     $22E8,$11,$04
            da     $2330,$10,$04
            da     $2378,$0F,$04
            da     $23C0,$0E,$04

Tbl_Explo
            da     0,36,48
            da     1732,29,44
            da     3012,23,32
            da     3752,19,30
            da     4326,18,24
            da     4762,15,22
            da     5096,14,20
            da     5380,12,16
            da     5576,10,14
            da     5720,9,12
            da     5832,8,12

Tbl_Tir
            da     0,14,16
            da     228,14,14
            da     428,10,10
            da     532,8,8
            da     600,7,6
            da     646,6,6
            da     686,5,6
            da     720,4,4
            da     740,4,4
            da     760,4,4
            da     780,3,3

Tbl_Pierre
            da     0,29,38
            da     1106,20,24
            da     1590,14,18
            da     1846,11,16
            da     2026,10,14
            da     2170,9,12
            da     2282,7,10
            da     2356,6,10

Tbl_Ombre
            da     0,12,26
            da     316,9,18
            da     482,6,14
            da     570,5,10
            da     624,4,8
            da     660,3,8
            da     688,2,6
            da     704,1,6

Tbl_Buisson
            da     0,29,36
            da     1048,18,24
            da     1484,14,18
            da     1740,11,14
            da     1898,9,12
            da     2010,8,10
            da     2094,7,10
            da     2168,6,8
            da     2220,5,8
            da     2264,5,6
            da     2298,4,6
            da     2326,4,6
            da     2354,4,6
            da     2383,2,6

Tbl_Ship
            da     0,35,46
            da     1614,22,30
            da     2278,16,24
            da     2666,13,18
            da     2904,10,16
            da     3068,9,14
            da     3198,7,12
            da     3286,6,10
            da     3350,6,8
            da     3402,5,8
            da     3446,4,8
            da     3482,4,8
            da     3518,4,6
            da     3546,3,6
            da     3568,3,6

Tbl_Trident
            da     0,48,32
            da     1540,42,28
            da     2720,34,24
            da     3540,23,16
            da     3912,18,14
            da     4168,15,12
            da     4352,12,10
            da     4476,11,8
            da     4568,7,4

Tbl_Robot
            da     $0000,$60,$1E    ; depth 0: 60x96
            da     $0B40,$48,$18    ; depth 1: 48x72
            da     $1200,$38,$12    ; depth 2: 36x56
            da     $15F0,$2A,$0E    ; depth 3: 28x42
            da     $183C,$22,$0C    ; depth 4: 24x34
            da     $19D4,$1C,$0A    ; depth 5: 20x28
            da     $1AEC,$17,$08    ; depth 6: 16x23
            da     $1BA4,$13,$08    ; depth 7: 16x19
            da     $1C3C,$10,$06    ; depth 8: 12x16
            da     $1C9C,$0E,$06    ; depth 9: 12x14
            da     $1CF0,$0B,$06    ; depth 10: 12x11
            da     $1D32,$09,$04    ; depth 11: 8x9
            da     $1D56,$08,$04    ; depth 12: 8x8
            da     $1D76,$06,$04    ; depth 13: 8x6
            da     $1D8E,$05,$04    ; depth 14: 8x5

Tbl_TirAnim
            da     0,14,15        ; frame 0: 0° (30x14 px)
            da     214,22,14      ; frame 1: 30° (28x22 px)
            da     526,28,11      ; frame 2: 60° (22x28 px)
            da     838,30,7       ; frame 3: 90° (14x30 px)
            da     1052,28,11     ; frame 4: 120° mirror of 2
            da     1364,22,14     ; frame 5: 150° mirror of 1
            da     1676,20,8      ; frame 6: depth 1 (16x20 px)
            da     1840,12,8      ; frame 7: depth 2 (16x12 px)
            da     1940,8,6       ; frame 8: depth 3 (12x8 px)
            da     1992,6,5       ; frame 9: depth 4 (10x6 px)
            da     2026,6,5       ; frame 10: depth 5 (10x6 px)
            da     2060,4,4       ; frame 11: depth 6 (8x4 px)
            da     2080,4,4       ; frame 12: depth 7 (8x4 px)
            da     2100,4,3       ; frame 13: depth 8 (6x4 px)
            da     2116,4,3       ; frame 14: depth 9 (6x4 px)

Tbl_Face
            da     0,76,32        ; [ 0] 64x76
            da     2436,51,20     ; [ 1] 40x51
            da     3460,38,16     ; [ 2] 32x38
            da     4072,30,14     ; [ 3] 28x30
            da     4496,25,12     ; [ 4] 24x25
            da     4800,22,10     ; [ 5] 20x22
            da     5024,19,8      ; [ 6] 16x19
            da     5180,15,8      ; [ 7] 16x15
            da     5304,15,7      ; [ 8] 14x15
            da     5413,13,7      ; [ 9] 14x13
            da     5508,13,5      ; [10] 10x13
            da     5577,12,5      ; [11] 10x12
            da     5641,11,5      ; [12] 10x11
            da     5700,9,5       ; [13] 10x9
            da     5749,9,5       ; [14] 10x9
            da     5798,8,3       ; [15] 6x8

Tbl_Der
            da     0,75,32        ; [ 0] 64x75
            da     2404,50,20     ; [ 1] 40x50
            da     3408,37,16     ; [ 2] 32x37
            da     4004,29,12     ; [ 3] 24x29
            da     4356,24,10     ; [ 4] 20x24
            da     4600,21,8      ; [ 5] 16x21
            da     4772,18,8      ; [ 6] 16x18
            da     4920,16,6      ; [ 7] 12x16
            da     5020,15,7      ; [ 8] 14x15
            da     5129,13,5      ; [ 9] 10x13
            da     5198,12,5      ; [10] 10x12
            da     5262,10,5      ; [11] 10x10
            da     5316,10,4      ; [12] 8x10
            da     5360,8,4       ; [13] 8x8
            da     5396,7,4       ; [14] 8x7
            da     5428,7,4       ; [15] 8x7

Tbl_Mid
            da     0,39,50        ; [ 0] 100x39
            da     1954,25,33     ; [ 1] 66x25
            da     2783,19,25     ; [ 2] 50x19
            da     3262,15,19     ; [ 3] 38x15
            da     3551,13,17     ; [ 4] 34x13
            da     3776,10,15     ; [ 5] 30x10
            da     3930,9,12      ; [ 6] 24x9
            da     4042,8,10      ; [ 7] 20x8
            da     4126,7,10      ; [ 8] 20x7
            da     4200,5,7       ; [ 9] 14x5
            da     4239,5,7       ; [10] 14x5
            da     4278,4,7       ; [11] 14x4
            da     4310,4,7       ; [12] 14x4
            da     4342,4,6       ; [13] 12x4
            da     4370,3,6       ; [14] 12x3

Tbl_Back
            da     0,50,28        ; [ 0] 56x50
            da     1404,33,18     ; [ 1] 36x33
            da     2002,25,14     ; [ 2] 28x25
            da     2356,20,12     ; [ 3] 24x20
            da     2600,15,10     ; [ 4] 20x15
            da     2754,14,8      ; [ 5] 16x14
            da     2870,12,7      ; [ 6] 14x12
            da     2958,10,6      ; [ 7] 12x10
            da     3022,10,6      ; [ 8] 12x10
            da     3086,8,5       ; [ 9] 10x8
            da     3130,7,4       ; [10] 8x7
            da     3162,8,4       ; [11] 8x8
            da     3198,6,5       ; [12] 10x6
            da     3232,5,4       ; [13] 8x5
            da     3256,5,4       ; [14] 8x5
            da     3280,5,4       ; [15] 8x5


; Enemy bullet sprites: built by tools/make_ebullet.py from the player shot
; (TIR.SHP) at build time: spun and scaled. 45 frames.
Tbl_Fire
            da     0,38,24       ; depth 0 spin 0: 48x38
            da     912,38,24     ; depth 0 spin 1: 48x38
            da     1824,38,24    ; depth 0 spin 2: 48x38
            da     2736,38,24    ; depth 0 spin 3: 48x38
            da     3648,38,24    ; depth 0 spin 4: 48x38
            da     4560,38,24    ; depth 0 spin 5: 48x38
            da     5472,30,18    ; depth 1 spin 0: 36x30
            da     6012,30,18    ; depth 1 spin 1: 36x30
            da     6552,30,18    ; depth 1 spin 2: 36x30
            da     7092,30,18    ; depth 1 spin 3: 36x30
            da     7632,30,18    ; depth 1 spin 4: 36x30
            da     8172,30,18    ; depth 1 spin 5: 36x30
            da     8712,23,14    ; depth 2 spin 0: 28x23
            da     9034,23,14    ; depth 2 spin 1: 28x23
            da     9356,23,14    ; depth 2 spin 2: 28x23
            da     9678,23,14    ; depth 2 spin 3: 28x23
            da     10000,23,14   ; depth 2 spin 4: 28x23
            da     10322,23,14   ; depth 2 spin 5: 28x23
            da     10644,19,12   ; depth 3 spin 0: 24x19
            da     10872,19,12   ; depth 3 spin 1: 24x19
            da     11100,19,12   ; depth 3 spin 2: 24x19
            da     11328,19,12   ; depth 3 spin 3: 24x19
            da     11556,19,12   ; depth 3 spin 4: 24x19
            da     11784,19,12   ; depth 3 spin 5: 24x19
            da     12012,15,10   ; depth 4 spin 0: 20x15
            da     12162,15,10   ; depth 4 spin 1: 20x15
            da     12312,15,10   ; depth 4 spin 2: 20x15
            da     12462,15,10   ; depth 4 spin 3: 20x15
            da     12612,15,10   ; depth 4 spin 4: 20x15
            da     12762,15,10   ; depth 4 spin 5: 20x15
            da     12912,13,8    ; depth 5 spin 0: 16x13
            da     13016,13,8    ; depth 5 spin 1: 16x13
            da     13120,13,8    ; depth 5 spin 2: 16x13
            da     13224,13,8    ; depth 5 spin 3: 16x13
            da     13328,13,8    ; depth 5 spin 4: 16x13
            da     13432,13,8    ; depth 5 spin 5: 16x13
            da     13536,5,6     ; depth 6: 12x5
            da     13566,4,6     ; depth 7: 12x4
            da     13590,4,4     ; depth 8: 8x4
            da     13606,3,4     ; depth 9: 8x3
            da     13618,2,4     ; depth 10: 8x2
            da     13626,2,2     ; depth 11: 4x2
            da     13630,2,2     ; depth 12: 4x2
            da     13634,2,2     ; depth 13: 4x2
            da     13638,2,2     ; depth 14: 4x2

; =====================================================================
; ShapeInfo — data-driven shape lookup table
; 6 bytes per entry: baseShape (word), maxDepth|numAnim (word), animSpeed (word)
;   baseShape: first compiled shape # for this type
;   maxDepth:  number of depth entries (low byte)
;   numAnim:   number of animation frames at depth 0 (high byte)
;   animSpeed: FrameTimer right-shift count (1=every 2, 2=every 4, 3=every 8)
; Index: 0=tree,1=rock,2=bush,3=bullet,4=explo,5-7=enemy slots 0-2,8=ebullet,
; 9=drgnHead,10=drgnBody,11=drgnBodyB,12=enemy slot 3
; Shape numbers: 24-91 shot/explosion, 156-171 Face, 172-186 Mid,
; 187-202 Back, 203-247 Fire, 256-319 scenery slots (16 each), 320-447
; enemy slots (32 each); slots are built per level.
; numAnim with bit 7 set ($80 + n): per-depth animation, 4 poses at each of
; the n nearest depths (frame = depth*4 + pose), then one still frame per
; depth (frame = 3n + depth). Otherwise numAnim frames shown at depth 0 or
; while the path holds the enemy open, then one frame per depth.
; =====================================================================
ShapeInfo
;          baseShape, numAnim*256+maxDepth, animSpeed
            da     SSLOT_BASE,0,0     ; scenery slot 0 (nature 0): set by LoadSets
            da     SSLOT_BASE+16,0,0  ; scenery slot 1 (nature 1)
            da     SSLOT_BASE+32,0,0  ; scenery slot 2 (nature 2)
            da     51,0*256+11,0      ; bullet:  base 51, 11 depths, 0 anim
            da     40,0*256+11,0      ; explo:   base 40, 11 depths, 0 anim
            da     ESLOT_BASE,0,0     ; enemy slot 0 ($83): set by LoadSets
            da     ESLOT_BASE+32,0,0  ; enemy slot 1 ($84)
            da     ESLOT_BASE+64,0,0  ; enemy slot 2 ($85)
            da     FIRE_BASE,6*256+15,0 ; ebullet: spun player shot (see EB_SPIN_DEPTHS)
            da     FACE_BASE,0*256+16,0 ; drgnHead: Face sprites, 16 depths
            da     MID_BASE,0*256+15,0  ; drgnBody: Mid sprites, 15 depths
            da     BACK_BASE,0*256+16,0 ; drgnBodyB: Back sprites, 16 depths
            da     ESLOT_BASE+96,0,0  ; enemy slot 3 ($8A)
            da     SSLOT_BASE+48,0,0  ; scenery slot 3 ($8B)

; =====================================================================
; ObjFlags — behaviour flags per object type, same order as ShapeInfo
; (index = NatToIdx2(nature)). See OF_* and docs/level-format.md.
; =====================================================================
ObjFlags
            da     0                                  ; scenery slot 0 (from its .SPR)
            da     0                                  ; scenery slot 1
            da     0                                  ; scenery slot 2
            da     0                                  ; player bullet
            da     0                                  ; explosion
            da     0                                  ; enemy slot 0 (from its .SPR)
            da     0                                  ; enemy slot 1
            da     0                                  ; enemy slot 2
            da     OF_SOLID+OF_SHOOT                  ; enemy bullet
            da     OF_SOLID+OF_SHOOT                  ; dragon head (BossHit: health)
            da     OF_SOLID+OF_SHOOT                  ; dragon body (Mid): absorbs shots
            da     OF_SOLID+OF_SHOOT                  ; dragon body (Back): absorbs shots
            da     0                                  ; enemy slot 3
            da     0                                  ; scenery slot 3

; Ping-pong animation table: 0,1,2,3 with delay at peak before reversing
; Sequence: 0,1,2,3,3,3,2,1  (hold frame 3 for 3 ticks, then reverse)
PINGPONG_LEN equ 8
PingPongTbl dfb    0,1,2,3,3,3,2,1

; Enemy bullet rotation ping-pong: 0,1,2,3,4,5,4,3,2,1 (period 10)
EBPingPong  dfb    0,1,2,3,4,5,4,3,2,1

; =====================================================================
; Asset table
; =====================================================================
AssetTbl
            adrl   FONT_BASE       ; FONT.BIN first (optional: no file, no
            adrl   _pFONT          ; text): LoadAssets shows the credits with it
            adrl   $450000         ; MUS/BLUE.WBNK (temp, overwritten by sprites)
            adrl   _pBLUEW
            adrl   $440000         ; MUS/BLUE.MONDAY (temp, overwritten by sprites)
            adrl   _pBLUEM
            adrl   $41B000         ; SHAPE.RUN
            adrl   _pSHAPER
            adrl   $400000         ; MOUNT
            adrl   _pMOUNT
            adrl   $412800         ; PIC/EXPLO.SHP
            adrl   _pEXPLO
            adrl   $414000         ; PIC/TIR.SHP
            adrl   _pTIR
            adrl   $415000         ; PIC/NUM.SHP
            adrl   _pNUM
            adrl   $416000         ; PIC/OMBRE.SHP
            adrl   _pOMBRE
            adrl   $41A200         ; PIC2/DIVERS.SHP
            adrl   _pDIVERS
            adrl   $425000         ; DRAGON/FACE.SHP
            adrl   _pFACE
            adrl   $429000         ; DRAGON/MID.SHP
            adrl   _pMID
            adrl   $435800         ; DRAGON/BACK.SHP (was $42B000: overlapped MID.SHP)
            adrl   _pBACK
            adrl   $430000         ; SIDEBAR
            adrl   _pSIDEBAR
            adrl   $432000         ; PIC/EBULLET.SHP (enemy bullets)
            adrl   _pFIRE
            adrl   LEVEL_BASE      ; LEVELS/L1.LVL (optional; see InitLevel)
            adrl   _pLEVEL
            adrl   TITLE_BASE      ; TITLE.BIN (optional: no title-font text)
            adrl   _pTITLE
            adrl   0               ; sentinel
            adrl   0

; =====================================================================
; GS/OS path strings
; =====================================================================
_pBLUEW     da    13
            asc   'MUS/BLUE.WBNK'
_pBLUEM     da    15
            asc   'MUS/BLUE.MONDAY'
_pSHAPER    da    9
            asc   'SHAPE.RUN'
_pMOUNT     da    5
            asc   'MOUNT'
_pEXPLO     da    13
            asc   'PIC/EXPLO.SHP'
_pTIR       da    11
            asc   'PIC/TIR.SHP'
_pNUM       da    11
            asc   'PIC/NUM.SHP'
_pOMBRE     da    13
            asc   'PIC/OMBRE.SHP'
_pSHIP      da    13
            asc   'PIC2/SHIP.SHP'
_pTRIDEN    da    16
            asc   'PIC2/TRIDENT.SHP'
_pDIVERS    da    15
            asc   'PIC2/DIVERS.SHP'
_pFACE      da    15
            asc   'DRAGON/FACE.SHP'
_pDER       da    14
            asc   'DRAGON/DER.SHP'
_pMID       da    14
            asc   'DRAGON/MID.SHP'
_pBACK      da    15
            asc   'DRAGON/BACK.SHP'
_pROBOT     da    13
            asc   'PIC/ROBOT.SHP'
_pTIRANIM   da    15
            asc   'PIC/TIRANIM.SHP'
_pSIDEBAR   da    7
            asc   'SIDEBAR'
_pFIRE      da    15
            asc   'PIC/EBULLET.SHP'
_pLEVEL     da    13
            asc   'LEVELS/L1.LVL'
_pFONT      da    8
            asc   'FONT.BIN'
_pTITLE     da    9
            asc   'TITLE.BIN'

; =====================================================================
; Stage Themes — per-stage palette data
;
; Each stage: 28 bytes
;   +0: checker light color (IIgs $0RGB) — palette 0 color $4
;   +2: checker dark color  (IIgs $0RGB) — palette 0 color $E
;   +4: 12 sky gradient colors (palettes 4-15, horizon→top)
;
; STAGE_SIZE = 28
; =====================================================================
STAGE_SIZE  equ    28
NUM_STAGES  equ    5

StageThemes
; --- Stage 1: Moot (green/cream checker, green→lavender sky) ---
            da     $0ADA              ; checker light: pale green
            da     $07A7              ; checker dark: sage
            da     $05C6              ; sky 4 (horizon): strong green
            da     $06C7              ; sky 5: bright green
            da     $07B8              ; sky 6: lighter green
            da     $08A9              ; sky 7: green-teal
            da     $099A              ; sky 8: teal
            da     $0A9B              ; sky 9: teal-purple
            da     $0B9C              ; sky 10: blue-lavender
            da     $0B9D              ; sky 11: light lavender
            da     $0C9E              ; sky 12: medium lavender
            da     $0CAE              ; sky 13: lavender
            da     $0CAE              ; sky 14: lavender
            da     $0CAE              ; sky 15: lavender

; --- Stage 2: Geeza (blue/white checker, blue→pink sky) ---
            da     $0DAF              ; checker light: light blue
            da     $068B              ; checker dark: med blue
            da     $04A8              ; sky 4: deep blue
            da     $05A9              ; sky 5: blue
            da     $069A              ; sky 6: blue-teal
            da     $079B              ; sky 7
            da     $08AC              ; sky 8: lighter blue
            da     $09BD              ; sky 9
            da     $0ABD              ; sky 10
            da     $0BCE              ; sky 11: pink-blue
            da     $0CCE              ; sky 12
            da     $0DDF              ; sky 13: pink
            da     $0DDF              ; sky 14
            da     $0DDF              ; sky 15

; --- Stage 3: Amar (red/orange checker, red→purple sky) ---
            da     $0FB6              ; checker light: bright orange
            da     $0A63              ; checker dark: dark red
            da     $0944              ; sky 4: dark red
            da     $0A55              ; sky 5
            da     $0B56              ; sky 6: red
            da     $0B67              ; sky 7
            da     $0C78              ; sky 8
            da     $0C79              ; sky 9: reddish purple
            da     $0D8A              ; sky 10
            da     $0D8B              ; sky 11: purple
            da     $0E9C              ; sky 12
            da     $0EAD              ; sky 13: blue-purple
            da     $0EAD              ; sky 14
            da     $0EAD              ; sky 15

; --- Stage 4: Ceiceil (yellow/brown checker, orange→blue sky) ---
            da     $0EC8              ; checker light: gold
            da     $0963              ; checker dark: brown
            da     $0874              ; sky 4: dark orange
            da     $0985              ; sky 5: orange
            da     $0A86              ; sky 6
            da     $0A97              ; sky 7
            da     $0BA8              ; sky 8
            da     $0CA9              ; sky 9
            da     $0CAA              ; sky 10: teal
            da     $0DBB              ; sky 11
            da     $0DBC              ; sky 12
            da     $0ECD              ; sky 13: blue
            da     $0ECD              ; sky 14
            da     $0ECD              ; sky 15

; --- Stage 5: Olisis (grey/white checker, grey→blue sky) ---
            da     $0CCC              ; checker light: light grey
            da     $0888              ; checker dark: medium grey
            da     $0677              ; sky 4: dark grey
            da     $0788              ; sky 5
            da     $0899              ; sky 6
            da     $089A              ; sky 7
            da     $099B              ; sky 8
            da     $0A9C              ; sky 9
            da     $0AAD              ; sky 10
            da     $0BAE              ; sky 11
            da     $0BBF              ; sky 12
            da     $0CCF              ; sky 13: blue-grey
            da     $0CCF              ; sky 14
            da     $0CCF              ; sky 15

; =====================================================================
; FTA Tables
; =====================================================================

; TBA — Screen row address table (200 entries, 2 bytes each)
; TBA[row] = $2000 + row * $A0
TBA
            hex   0020A0204021E02180222023C0236024
            hex   0025A0254026E02680272028C0286029
            hex   002AA02A402BE02B802C202DC02D602E
            hex   002FA02F4030E03080312032C0326033
            hex   0034A0344035E03580362037C0376038
            hex   0039A039403AE03A803B203CC03C603D
            hex   003EA03E403FE03F80402041C0416042
            hex   0043A0434044E04480452046C0466047
            hex   0048A0484049E049804A204BC04B604C
            hex   004DA04D404EE04E804F2050C0506051
            hex   0052A0524053E05380542055C0556056
            hex   0057A0574058E0588059205AC05A605B
            hex   005CA05C405DE05D805E205FC05F6060
            hex   0061A0614062E06280632064C0646065
            hex   0066A0664067E06780682069C069606A
            hex   006BA06B406CE06C806D206EC06E606F
            hex   0070A0704071E07180722073C0736074
            hex   0075A0754076E07680772078C0786079
            hex   007AA07A407BE07B807C207DC07D607E
            hex   007FA07F4080E08080812082C0826083
            hex   0084A0844085E08580862087C0876088
            hex   0089A089408AE08A808B208CC08C608D
            hex   008EA08E408FE08F80902091C0916092
            hex   0093A0934094E09480952096C0966097
            hex   0098A0984099E099809A209BC09B609C

; TBL_MSK — Auto-mask lookup (256 bytes)
; Color $E nibbles → mask bits $F
TBL_MSK
            hex   00000000000000000000000000000F00
            hex   00000000000000000000000000000F00
            hex   00000000000000000000000000000F00
            hex   00000000000000000000000000000F00
            hex   00000000000000000000000000000F00
            hex   00000000000000000000000000000F00
            hex   00000000000000000000000000000F00
            hex   00000000000000000000000000000F00
            hex   00000000000000000000000000000F00
            hex   00000000000000000000000000000F00
            hex   00000000000000000000000000000F00
            hex   00000000000000000000000000000F00
            hex   00000000000000000000000000000F00
            hex   00000000000000000000000000000F00
            hex   F0F0F0F0F0F0F0F0F0F0F0F0F0F0FFF0
            hex   00000000000000000000000000000F00

; =====================================================================
; Variables
; =====================================================================

; --- LoadOneFile ---
LF_Path     ds    4
LF_DestAddr ds    4

; --- Asset loading state ---
LoadSuccess ds    2
LoadCount   ds    2
FileIdx     ds    2

; --- DrawFileBlock ---
_bcolor     ds    2
_bbase      ds    2

; --- AssetPtrs: 24-bit address of each loaded asset (4 bytes/slot) ---
AssetPtrs   ds    4*32               ; one per AssetTbl entry (22 now)

; --- Game state ---
HarrierRow  ds    2
HarrierCol  ds    2
Shape_Man   ds    2
FrameTimer  ds    2
AnimClock   ds    2                  ; +1 per frame; drives sprite animations
                                     ; (FrameTimer only runs while walking)
QuitFlag    ds    2
Ligne_Damier da   $C5-$3C           ; horizon line (same as FTA)
Coordonnee_X da   0                 ; horizontal scroll position
V_X          ds   2                  ; lateral scroll velocity (signed)

; Table_Vitesse — lateral scroll speed from Harrier X position
; Mouse: HarrierCol/2 → index 0-63. 64 entries.
Table_Vitesse
;             center=32, symmetric ±
            ds    6,$FD               ;  0- 5: speed -3
            ds    6,$FE               ;  6-11: speed -2
            ds    6,$FF               ; 12-17: speed -1
            ds    14,$00              ; 18-31: no scroll
;           --- center (index 32) ---
            ds    14,$00              ; 32-45: no scroll
            ds    6,$01               ; 46-51: speed +1
            ds    6,$02               ; 52-57: speed +2
            ds    6,$03               ; 58-63: speed +3
            ds    4,$03               ; 64-67: padding

; Table_Ciel — sky gradient palette assignments per row
; Read from horizon upward. Arcade Stage 1: green near mountains → lavender.
Table_Ciel
            ds    2,4                ; horizon: strong green
            ds    3,5                ; bright green
            ds    3,6                ; lighter green
            ds    3,7                ; green-teal
            ds    2,8                ; teal
            ds    2,9                ; teal-purple
            ds    2,10               ; blue-lavender
            ds    2,11               ; light lavender
            ds    2,12               ; medium lavender
            ds    119,13             ; lavender (rest of sky)
            ds    5,5
            ds    5,4                ; top: darkest
            ds    28,4               ; padding to cover max 140 sky rows

; =====================================================================
; Object array — MAX_OBJECTS slots × OBJ_SIZE bytes
; =====================================================================
ObjArray    ds     MAX_OBJECTS*OBJ_SIZE
ObjZ        ds     MAX_OBJECTS*OBJ_SIZE ; Z (1/16 depth), same stride as ObjArray

; --- Level system (docs/level-format.md) ---
ScrollSpeed da     DEFAULT_SPEED    ; Z units per frame
LevelActive ds     2                ; non-zero = valid level loaded
LevelEvtOn  ds     2                ; non-zero = events still to process
LevelFirst  ds     2                ; offset of first event (for LOOP)
LevelEvt    ds     2                ; offset of next event
LevelStep   ds     2                ; distance travelled, in steps (16 Z)
LevelFrac   ds     2                ; leftover Z units (0-15)
AmbDensity  ds     2                ; ambient spawn chance per roll (/256)
AmbSpread   ds     2                ; ambient X half-range (0-127)
AmbCount    ds     2                ; ambient mix entries
AmbTbl      ds     AMB_MAX*4        ; type, cumWeight, altMin, altMax
_ambFree    ds     2                ; free scenery slots this frame
_ambTries   ds     2
_lvLen      ds     2
_lvTmp      ds     2
_lvTmp2     ds     2
_spType     ds     2                ; SpawnScenery inputs
_spX        ds     2
_spAlt      ds     2
_spFlags    ds     2
_gStep      ds     2                ; ground scroll step this frame
Shape_Largeur ds   NUM_SHAPES       ; width in bytes per shape number (set by CompileOneType)

WaveTimer   da     90               ; (legacy, unused by script system)
WaveType    da     0                ; (legacy, unused by script system)
ShipMoveCount da   0                ; (unused, kept for alignment)

; Level script state
GameFrame   ds     2                ; global frame counter (incremented each frame)
ScriptPtr   ds     2                ; pointer to current level script data
ScriptIdx   ds     2                ; byte offset into script (past header)
ScriptActive ds    2                ; non-zero = script running
SlotLocked  ds     2                ; bitmask: locked slots (no random respawn)
SlotIndestr ds     2                ; bitmask: indestructible slots (bullets bounce)

; =====================================================================
; Path-based movement state — 4 enemy slots (8-11)
; PathPtr=0 means use old depth-indexed curves.
; PathPtr!=0 points to a path table (relative to PathTable base).
; =====================================================================
NUM_ENEMY_SLOTS equ 8
PathPtr     ds     NUM_ENEMY_SLOTS*2   ; path table address (0=legacy mode)
PathFrame   ds     NUM_ENEMY_SLOTS*2   ; current frame within path
LingerTimer ds     NUM_ENEMY_SLOTS*2   ; frames remaining at depth 0 (0=not lingering)
; Wave enemies (level paths): see LevelWave / WaveEnemy
EnPath      ds     NUM_ENEMY_SLOTS*2   ; path offset in the level file (0 = none)
EnFrame     ds     NUM_ENEMY_SLOTS*2   ; next path frame
EnDelay     ds     NUM_ENEMY_SLOTS*2   ; frames before it appears
EnXOfs      ds     NUM_ENEMY_SLOTS*2   ; member x offset
EnMirror    ds     NUM_ENEMY_SLOTS*2   ; 1 = path flipped left/right
EnAltOfs    ds     NUM_ENEMY_SLOTS*2   ; member altitude offset (formations)
EnSight     ds     NUM_ENEMY_SLOTS*2   ; nonzero: play 'sight' when it appears
EnLast      ds     NUM_ENEMY_SLOTS*2   ; path frame sampled this frame
EnOpen      ds     NUM_ENEMY_SLOTS*2   ; 1 = path says open: animate at any depth,
                                       ;     no player collision

; Boss position history ring buffer — segments trail the head
; Level boss (LevelBoss / BossUpdate): body positions are precomputed by
; the compiler per head path frame (tools/levelc.py, boss body table)
BossActive  ds     2                    ; non-zero = boss on screen
BossHealth  ds     2                    ; hits remaining (head only)
BossHeadSlot ds    2                    ; ObjArray offset of the head
BossSegs    ds     2                    ; body segments (in the slots after the head)
BossBody    ds     2                    ; offset of the body table in the level file
BossXOfs    ds     2                    ; boss x offset (added to body x too)
BossPal     ds     2                    ; offset of the boss palette table (0 = none)
BossPalCount ds    2                    ; colour sets
BossPalEvery ds    2                    ; frames per set
BossPalN2   ds     2                    ; slots * 2
BossPalPhase ds    2                    ; set shown
BossPalTimer ds    2                    ; frames until the next set
BossPalSave ds     32                   ; the slots' original colours
BossPalStages ds   2                    ; damage palette: hits -> set table
BossMaxHealth ds   2                    ; health at spawn
PBulDefl    ds     8                    ; per player bullet: deflected x step (0 = no)
DEFL_DX     equ    6                    ; deflected shot: world x per frame
DEFL_RISE   equ    14                   ; ...and altitude per frame

; Enemy bullet velocity arrays (4 slots, word each)
NUM_EBULLET_SLOTS equ 8
EBulletDAlt  ds     NUM_EBULLET_SLOTS*2  ; altitude velocity (signed, per frame)
EBulletTimer ds     NUM_EBULLET_SLOTS*2  ; frames until next depth decrement
EBulletScrX  ds     NUM_EBULLET_SLOTS*2  ; screen-space X offset (signed, from center)
EBulletScrDX ds     NUM_EBULLET_SLOTS*2  ; screen-space X velocity (signed, per frame)
_ebSign      ds     2
_ebAbs       ds     2
_ebSaveX     ds     2
_ebSaveY     ds     2
_tebTarget   ds     2
_tebDelta    ds     2

; Reciprocal table: EBInvDecal[d] = 4096 / Decalage_Y[d], clamped to 255
; Used to convert screen-space offset to world-space: worldDX = scrDX * EBInvDecal / 256
EBInvDecal   dfb    73               ; depth 0: 4096/56
             dfb    93               ; depth 1: 4096/44
             dfb    120              ; depth 2: 4096/34
             dfb    146              ; depth 3: 4096/28
             dfb    186              ; depth 4: 4096/22
             dfb    228              ; depth 5: 4096/18
             dfb    255              ; depth 6: 4096/15 (clamped)
             dfb    255              ; depth 7: 4096/12 (clamped)
             dfb    255              ; depth 8: 4096/10 (clamped)
             dfb    255              ; depth 9: 4096/8  (clamped)

; Ship altitude curve indexed by depth (0=close, 14=far)
; Low at horizon, rises to peak mid-flight, descends as it passes player
ShipAltCurve
            dfb    $20              ; depth 0: low (swooping past)
            dfb    $28              ; depth 1
            dfb    $35              ; depth 2
            dfb    $40              ; depth 3
            dfb    $4A              ; depth 4
            dfb    $55              ; depth 5: rising
            dfb    $5E              ; depth 6
            dfb    $65              ; depth 7: peak
            dfb    $60              ; depth 8
            dfb    $58              ; depth 9: descending
            dfb    $4E              ; depth 10
            dfb    $42              ; depth 11
            dfb    $38              ; depth 12
            dfb    $30              ; depth 13: low at horizon
            dfb    $2A              ; depth 14: spawn altitude

; Wave formation: 4 ships, horizontal offsets from Coordonnee_X
WaveShipHori
            da     $FFD0            ; ship 0: -48 (left)
            da     $FFE8            ; ship 1: -24 (center-left)
            da     $0018            ; ship 2: +24 (center-right)
            da     $0030            ; ship 3: +48 (right)

; Trident formation: per-trident spawn altitude (triangle: middle is higher)
TridentAlt
            dfb    $2A              ; trident 0 (left):   same as ShipAltCurve[14]
            dfb    $50              ; trident 1 (middle): raised
            dfb    $2A              ; trident 2 (right):  same

; Wave formation: direction sign (stored in high byte of S_Altitude)
; $0100 = drift right, $FF00 = drift left
WaveShipDir
            da     $0100            ; ship 0: drift right
            da     $0100            ; ship 1: drift right
            da     $FF00            ; ship 2: drift left
            da     $FF00            ; ship 3: drift left

; Path stagger: starting PathFrame per ship for "following" effect
; Higher = starts moving sooner (less padding to wait through)
; Word table — indexed by Y (0,2,4,6)
PathStagger
            da     9               ; ship 0: starts immediately
            da     6               ; ship 1: 3 frames behind
            da     3               ; ship 2: 6 frames behind
            da     0               ; ship 3: 9 frames behind

; Ship horizontal velocity curve indexed by depth (0=close, 14=far)
; Magnitude only — direction comes from WaveShipDir
; Starts slow at horizon, accelerates as ships get closer
ShipXCurve
            dfb    $06              ; depth 0: fast (close, swooping past)
            dfb    $06              ; depth 1
            dfb    $05              ; depth 2
            dfb    $05              ; depth 3
            dfb    $04              ; depth 4
            dfb    $04              ; depth 5
            dfb    $03              ; depth 6
            dfb    $03              ; depth 7: mid-flight
            dfb    $02              ; depth 8
            dfb    $02              ; depth 9
            dfb    $02              ; depth 10
            dfb    $01              ; depth 11
            dfb    $01              ; depth 12
            dfb    $01              ; depth 13
            dfb    $00              ; depth 14: stationary at spawn

; =====================================================================
; Path tables — time-indexed enemy movement
; Format: byte 0 = numFrames, byte 1 = loopFrame ($FF=no loop)
;   then 3 bytes per frame: dHori (signed), dDepth (signed), altitude (unsigned)
; =====================================================================

; Single ship path: cruise right at depth 12 (high), then dive toward lower-left
; Starts at depth 12 far left off-screen, altitude $C0.
; Phase 1: fly right 15 frames at constant depth 12
; Phase 2: approach player (dDepth=-1) curving left, descending 12 frames
; Ship path: cruise right at depth 8 (visible), then approach toward lower-left
; Depth 8: Decalage_Y=10, so dHori=10 → ~6 screen pixels/frame.
; At depth 12 it was only ~1.5 px/frame — nearly invisible.
Path_ArcadeShips
            dfb    36               ; numFrames
            dfb    $FF              ; loopFrame ($FF = no loop)
            ; -- Phase 1: cruise right at depth 8, high altitude --
            dfb    10,0,$B0         ; f0
            dfb    10,0,$B0         ; f1
            dfb    10,0,$B0         ; f2
            dfb    10,0,$B0         ; f3
            dfb    10,0,$B0         ; f4
            dfb    10,0,$B0         ; f5
            dfb    10,0,$B0         ; f6
            dfb    10,0,$B0         ; f7
            dfb    10,0,$B0         ; f8
            dfb    10,0,$B0         ; f9
            dfb    10,0,$B0         ; f10
            dfb    10,0,$B0         ; f11
            dfb    10,0,$B0         ; f12
            dfb    10,0,$B0         ; f13
            dfb    10,0,$B0         ; f14
            dfb    10,0,$A8         ; f15: start descending
            dfb    10,0,$A0         ; f16
            dfb    8,0,$98          ; f17
            dfb    6,0,$90          ; f18: slowing right
            dfb    4,0,$88          ; f19
            ; -- Phase 2: approach every other frame, curving left --
            dfb    2,$FF,$80        ; f20: depth 8→7, still right
            dfb    0,0,$78          ; f21: hold depth
            dfb    $FE,$FF,$70      ; f22: depth 7→6, curving left
            dfb    $FC,0,$68        ; f23: hold
            dfb    $FC,$FF,$60      ; f24: depth 6→5
            dfb    $F8,0,$58        ; f25: hold
            dfb    $F8,$FF,$50      ; f26: depth 5→4
            dfb    $F8,0,$48        ; f27: hold
            dfb    $F8,$FF,$40      ; f28: depth 4→3
            dfb    $F8,0,$38        ; f29: hold
            dfb    $F8,$FF,$30      ; f30: depth 3→2
            dfb    $F8,0,$28        ; f31: hold
            dfb    $F8,$FF,$20      ; f32: depth 2→1
            dfb    $F8,0,$18        ; f33: hold
            dfb    $F8,$FF,$10      ; f34: depth 1→0
            dfb    $F8,0,$08        ; f35: close, low

; Fire frame tables — which path frames trigger enemy bullet spawn
; Terminated by $FF
ShipFireFrames  dfb  18,$FF            ; ships fire at frame 18 (mid-cruise)

; Slot bit lookup: word table, SlotBitTbl[slot*2] = 1 << slot (slots 0-15).
; Index with ObjArray offset / 4 (= slot * 2).
SlotBitTbl  da     $0001,$0002,$0004,$0008,$0010,$0020,$0040,$0080
            da     $0100,$0200,$0400,$0800,$1000,$2000,$4000,$8000

; =====================================================================
; Level 1 Script — reproduces the original 4-wave cycle
; Header: loopOffset (word) — byte offset to loop target within events
;   $0000 = loop to first event, $FFFF = no loop
; Events sorted by frame number. Each event starts with frame(word).
; =====================================================================
Level1Script
            da     0                ; loopOffset = 0 → loop to first event
            ; --- 1 ship: cruise right high, then dive lower-left ---
            da     60               ; trigger at frame 60 (~1 sec)
            dfb    CMD_WAVE         ; opcode
            dfb    SHIP_NATURE      ; nature ($83)
            dfb    1                ; speed
            dfb    4                ; count (1 ship)
            dfb    ENEMY_START      ; startSlot (8)
            da     Path_ArcadeShips ; pathPtr
            dfb    8                ; startDepth (visible size, Decalage_Y=10)
            da     $00B0            ; startAlt (high, matches path f0)
            da     $FF60            ; horiBase (-$A0 = far left off screen)
            dfb    0                ; horiSpacing
            dfb    2                ; frameStagger
            ; --- Loop back after ship is done ---
            da     150              ; end/loop at frame 150
            dfb    CMD_END

; Reciprocal table: 256/depth for depths 0-15 (used for integer division)
; RecipTable[d] = round(256/d), RecipTable[0] = 0 (unused)
RecipTable  dfb    0                ; depth 0: unused
            dfb    255              ; depth 1: 256/1 (clamped to 255)
            dfb    128              ; depth 2: 256/2
            dfb    85               ; depth 3: 256/3
            dfb    64               ; depth 4: 256/4
            dfb    51               ; depth 5: 256/5
            dfb    43               ; depth 6: 256/6
            dfb    37               ; depth 7: 256/7
            dfb    32               ; depth 8: 256/8
            dfb    28               ; depth 9: 256/9
            dfb    26               ; depth 10: 256/10
            dfb    23               ; depth 11: 256/11
            dfb    21               ; depth 12: 256/12
            dfb    20               ; depth 13: 256/13
            dfb    18               ; depth 14: 256/14
            dfb    17               ; depth 15: 256/15

; =====================================================================

; DecZ4[z] = 4 x the perspective factor at z (1/16 depth steps), linear
; between Decalage_Y[z>>4] and the next depth: enemies on paths slide
; smoothly between depths instead of jumping at each whole depth (at
; z = depth*16 it is exactly 4 x Decalage_Y[depth]). Generated; see
; tools/levelc.py dec4().
DecZ4
            hex    E0DDDAD7D4D1CECBC8C5C2BFBCB9B6B3
            hex    B0AEABA9A6A4A19F9C9A979592908D8B
            hex    8887858482817F7E7C7B797876757372
            hex    706F6D6C6A696766646361605E5D5B5A
            hex    5857565554535251504F4E4D4C4B4A49
            hex    4847474645444443424141403F3E3E3D
            hex    3C3B3B3A393838373635353433323231
            hex    30302F2F2E2E2D2D2C2C2B2B2A2A2929
            hex    28282727262625252424232322222121
            hex    20201F1F1E1E1D1D1C1C1B1B1A1A1919
            hex    18181817171717161616161515151514
            hex    14141413131313121212121111111110
            hex    1010100F0F0F0F0E0E0E0E0D0D0D0D0C
            hex    0C0C0C0B0B0B0B0A0A0A0A0909090908
            hex    08080807070707060606060505050504
            hex    04040404040404040404040404040404

; Decalage_Y — perspective scaling per depth level (FTA's SPACE.S)
; Index by depth (0=near, 15=far). Value = rows below horizon.
; =====================================================================
Decalage_Y  dfb    56,44,34,28,22,18,15,12,10,8,6,5,4,3,2,1
SegSelf     adrl   SegSelf          ; relocated to its own address: test tools
                                    ; use it to tell the live segment from copies

; =====================================================================
; Shape_Hauteur — sprite height (rows) indexed by TABLE_ROUT entry
; (0-23: damier/man, unused)
; =====================================================================
Shape_Hauteur
            ds     NUM_SHAPES,0   ; set by CompileOneType (= row count)

; =====================================================================
; MULTI lookup tables (FTA's SPACE.S)
; =====================================================================

; HAUTBAS — high nibble of Y replicated across all positions
HAUTBAS     hex    00000000000000000000000000000000
            hex    01010101010101010101010101010101
            hex    02020202020202020202020202020202
            hex    03030303030303030303030303030303
            hex    04040404040404040404040404040404
            hex    05050505050505050505050505050505
            hex    06060606060606060606060606060606
            hex    07070707070707070707070707070707
            hex    08080808080808080808080808080808
            hex    09090909090909090909090909090909
            hex    0A0A0A0A0A0A0A0A0A0A0A0A0A0A0A0A
            hex    0B0B0B0B0B0B0B0B0B0B0B0B0B0B0B0B
            hex    0C0C0C0C0C0C0C0C0C0C0C0C0C0C0C0C
            hex    0D0D0D0D0D0D0D0D0D0D0D0D0D0D0D0D
            hex    0E0E0E0E0E0E0E0E0E0E0E0E0E0E0E0E
            hex    0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F

; BASHAUT — low nibble of Y shifted to high nibble
BASHAUT     hex    00102030405060708090A0B0C0D0E0F0
            hex    00102030405060708090A0B0C0D0E0F0
            hex    00102030405060708090A0B0C0D0E0F0
            hex    00102030405060708090A0B0C0D0E0F0
            hex    00102030405060708090A0B0C0D0E0F0
            hex    00102030405060708090A0B0C0D0E0F0
            hex    00102030405060708090A0B0C0D0E0F0
            hex    00102030405060708090A0B0C0D0E0F0
            hex    00102030405060708090A0B0C0D0E0F0
            hex    00102030405060708090A0B0C0D0E0F0
            hex    00102030405060708090A0B0C0D0E0F0
            hex    00102030405060708090A0B0C0D0E0F0
            hex    00102030405060708090A0B0C0D0E0F0
            hex    00102030405060708090A0B0C0D0E0F0
            hex    00102030405060708090A0B0C0D0E0F0
            hex    00102030405060708090A0B0C0D0E0F0

; BASBAS — low nibble identity
BASBAS      hex    000102030405060708090A0B0C0D0E0F
            hex    000102030405060708090A0B0C0D0E0F
            hex    000102030405060708090A0B0C0D0E0F
            hex    000102030405060708090A0B0C0D0E0F
            hex    000102030405060708090A0B0C0D0E0F
            hex    000102030405060708090A0B0C0D0E0F
            hex    000102030405060708090A0B0C0D0E0F
            hex    000102030405060708090A0B0C0D0E0F
            hex    000102030405060708090A0B0C0D0E0F
            hex    000102030405060708090A0B0C0D0E0F
            hex    000102030405060708090A0B0C0D0E0F
            hex    000102030405060708090A0B0C0D0E0F
            hex    000102030405060708090A0B0C0D0E0F
            hex    000102030405060708090A0B0C0D0E0F
            hex    000102030405060708090A0B0C0D0E0F
            hex    000102030405060708090A0B0C0D0E0F

; MULTIT1 — 4-bit × 4-bit product table (256 bytes)
MULTIT1     hex    00000000000000000000000000000000
            hex    000102030405060708090A0B0C0D0E0F
            hex    00020406080A0C0E10121416181A1C1E
            hex    000306090C0F1215181B1E2124272A2D
            hex    0004080C1014181C2024282C3034383C
            hex    00050A0F14191E23282D32373C41464B
            hex    00060C12181E242A30363C42484E545A
            hex    00070E151C232A31383F464D545B6269
            hex    00081018202830384048505860687078
            hex    0009121B242D363F48515A636C757E87
            hex    000A141E28323C46505A646E78828C96
            hex    000B16212C37424D58636E79848F9AA5
            hex    000C1824303C4854606C7884909CA8B4
            hex    000D1A2734414E5B6875828F9CA9B6C3
            hex    000E1C2A38465462707E8C9AA8B6C4D2
            hex    000F1E2D3C4B5A69788796A5B4C3D2E1

; MULTIT2 — crossed-nibble correction table (512 bytes)
MULTIT2     hex    00000000000000000000000000000000
            hex    00000000000000000000000000000000
            hex    00001000200030004000500060007000
            hex    80009000A000B000C000D000E000F000
            hex    00002000400060008000A000C000E000
            hex    00012001400160018001A001C001E001
            hex    0000300060009000C000F00020015001
            hex    8001B001E001100240027002A002D002
            hex    000040008000C000000140018001C001
            hex    000240028002C002000340038003C003
            hex    00005000A000F00040019001E0013002
            hex    8002D00220037003C00310046004B004
            hex    00006000C00020018001E0014002A002
            hex    00036003C00320048004E0044005A005
            hex    00007000E0005001C0013002A0021003
            hex    8003F0036004D0044005B00520069006
            hex    00008000000180010002800200038003
            hex    00048004000580050006800600078007
            hex    000090002001B0014002D0026003F003
            hex    80041005A0053006C0065007E0077008
            hex    0000A0004001E00180022003C0036004
            hex    0005A0054006E00680072008C0086009
            hex    0000B00060011002C00270032004D004
            hex    80053006E00690074008F008A009500A
            hex    0000C000800140020003C00380044005
            hex    0006C006800740080009C009800A400B
            hex    0000D000A001700240031004E004B005
            hex    800650072008F008C009900A600B300C
            hex    0000E000C001A0028003600440052006
            hex    0007E007C008A009800A600B400C200D
            hex    0000F000E001D002C003B004A0059006
            hex    800770086009500A400B300C200D100E

; =====================================================================
; Quit record / app state
; =====================================================================
qtRec       dw  $0002     ; pCount = 2
            adrl $00000000 ; return to Finder (pathname = null)
            dw  $0000     ; flags = 0

MyDirectPage ds   2
MyUserId     ds   2
