import {
  useMemo,
  useRef,
  useState,
  type ComponentProps,
  type CSSProperties,
  type KeyboardEvent,
} from 'react'
import { AnimatePresence, motion } from 'framer-motion'
import BlurText from './components/reactbits/BlurText'
import DotField from './components/reactbits/DotField'
import GradientText from './components/reactbits/GradientText'
import Magnet from './components/reactbits/Magnet'
import SpotlightCard from './components/reactbits/SpotlightCard'
import './components/reactbits/reactbits-theme.css'
import { ShinyButton } from './components/ShinyButton'
import { useFlasher } from './hooks/useFlasher'
import { cn } from './lib/utils'
import { windowControls } from './lib/windowControls'
import imgUnplug from './assets/unlock/unplug.svg'
import imgPlugMenu from './assets/unlock/plug-menu.svg'
import imgFourButtons from './assets/unlock/four-buttons.svg'
import imgVerify from './assets/unlock/verify.svg'
import appMark from './assets/app-mark.png'

type Firmware = {
  id: number
  name: string
  tag: string
  desc: string
  becomes: string
  tint: string
}

const FIRMWARES: Firmware[] = [
  {
    id: 1,
    name: '圆形去死区',
    tag: '推荐',
    desc: '有线和蓝牙共用一条曲线，外圈接近正圆',
    becomes: '045E:028E · Xbox 360',
    tint: '66, 133, 244',
  },
  {
    id: 2,
    name: '方形去死区',
    tag: '原厂手感',
    desc: '去死区但保留原厂方形包络，对角可到 1.41',
    becomes: '045E:028E · Xbox 360',
    tint: '251, 188, 4',
  },
  {
    id: 3,
    name: 'Stadia 模式',
    tag: '1000Hz',
    desc: '不变 Xbox，有线 250/500/1000Hz，双链路去死区',
    becomes: '18D1:9400 · Stadia',
    tint: '234, 67, 53',
  },
]

const STEPS = [
  { key: 'connect', label: '连接手柄' },
  { key: 'sdp', label: '进入 SDP' },
  { key: 'pick', label: '选择固件' },
  { key: 'flash', label: '刷写验收' },
] as const

const UNLOCK_STEPS = [
  {
    img: imgUnplug,
    title: '拔掉 USB 线，让手柄关机',
    note: '如果灯又亮起，长按 Stadia 键 4 秒关机',
  },
  {
    img: imgPlugMenu,
    title: '按住 ··· 不放，同时把线插上',
    note: '状态灯应保持熄灭；如果亮了，拔掉重来',
  },
  {
    img: imgFourButtons,
    title: '同时按一下 ··· + 助理 + A + Y',
    note: '按完手柄不会有任何反馈，这是正常的',
  },
] as const

/* ------------------------------------------------------------------ helpers */
const fmtSize = (b: number) =>
  b >= 1048576 ? `${(b / 1048576).toFixed(2)} MB` : `${Math.max(1, Math.round(b / 1024))} KB`

const fmtTime = (s: number) =>
  s >= 60 ? `${Math.floor(s / 60)} 分 ${Math.round(s % 60)} 秒` : `${Math.round(s)} 秒`

/* ------------------------------------------------------------------ atoms */

function StatusDot({ tone }: { tone: 'idle' | 'live' | 'ok' | 'warn' | 'bad' }) {
  const color = {
    idle: 'bg-mist-500',
    live: 'bg-stadia-blue',
    ok: 'bg-ok',
    warn: 'bg-warn',
    bad: 'bg-danger',
  }[tone]
  return (
    <span className="relative flex h-2.5 w-2.5">
      <span
        className={cn(
          'absolute inset-0 rounded-full',
          color,
          tone !== 'idle' && 'animate-ping opacity-40',
        )}
      />
      <span className={cn('relative h-2.5 w-2.5 rounded-full', color)} />
    </span>
  )
}

/** Uniform 12×12 SVG icons so all three window buttons share one optical center. */
function WinIcon({ kind }: { kind: 'min' | 'max' | 'restore' | 'close' }) {
  const common = {
    width: 12,
    height: 12,
    viewBox: '0 0 12 12',
    fill: 'none',
    stroke: 'currentColor',
    strokeWidth: 1.3,
    strokeLinecap: 'round' as const,
    strokeLinejoin: 'round' as const,
  }
  if (kind === 'min') return <svg {...common}><path d="M2 6h8" /></svg>
  if (kind === 'max') return <svg {...common}><rect x="2.5" y="2.5" width="7" height="7" rx="0.5" /></svg>
  if (kind === 'restore') {
    return (
      <svg {...common}>
        <rect x="4" y="2" width="6" height="6" rx="0.5" />
        <path d="M7.8 8.2H2.8a.8.8 0 0 1-.8-.8V2.8" />
      </svg>
    )
  }
  return <svg {...common}><path d="M2.5 2.5l7 7M9.5 2.5l-7 7" /></svg>
}

/** React Bits Magnet wrapper: the button eases toward the pointer and springs back. */
function MagButton(props: ComponentProps<typeof ShinyButton>) {
  return (
    <Magnet
      padding={72}
      magnetStrength={1.7}
      maxOffset={10}
      spring={{ stiffness: 260, damping: 15, mass: 0.65 }}
      wrapperClassName="inline-flex"
      innerClassName="inline-flex"
    >
      <ShinyButton {...props} />
    </Magnet>
  )
}

/** React Bits BlurText: words resolve out of blur with spring motion. */
function BlurHeading({
  text,
  center = false,
  className,
}: {
  text: string
  center?: boolean
  className?: string
}) {
  return (
    <BlurText
      text={text}
      animateBy="words"
      direction="top"
      effect="blur"
      trigger="load"
      delay={42}
      stepDuration={0.52}
      blur={10}
      distance={18}
      className={cn(center && 'justify-center', className)}
    />
  )
}

function BlurCopy({
  text,
  center = false,
  className,
}: {
  text: string
  center?: boolean
  className?: string
}) {
  return (
    <BlurText
      text={text}
      animateBy="words"
      direction="top"
      effect="blur"
      trigger="load"
      delay={26}
      stepDuration={0.42}
      blur={6}
      distance={10}
      className={cn(center && 'justify-center', className)}
    />
  )
}

function StepRail({ active }: { active: number }) {
  return (
    <ol className="flex flex-col gap-1">
      {STEPS.map((s, i) => {
        const done = i < active
        const cur = i === active
        return (
          <li key={s.key} className="flex items-center gap-3 py-1.5">
            <span
              className={cn(
                'flex h-6 w-6 shrink-0 items-center justify-center rounded-full border font-mono text-[11px] transition-colors',
                done && 'border-ok/40 bg-ok/10 text-ok',
                cur && 'border-stadia-blue/60 bg-stadia-blue/15 text-stadia-blue',
                !done && !cur && 'border-white/10 text-mist-600',
              )}
            >
              {done ? '✓' : i + 1}
            </span>
            <span
              className={cn(
                'text-[13px] transition-colors',
                cur ? 'text-mist-100' : done ? 'text-mist-300' : 'text-mist-600',
              )}
            >
              {s.label}
            </span>
          </li>
        )
      })}
    </ol>
  )
}

function FirmwareCard({
  fw,
  selected,
  onSelect,
}: {
  fw: Firmware
  selected: boolean
  onSelect: () => void
}) {
  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault()
      onSelect()
    }
  }

  const mix = selected ? 18 : 7
  const surface = `color-mix(in srgb, rgba(13, 14, 19, 0.86) ${100 - mix}%, rgb(${fw.tint}) ${mix}%)`
  const border = selected ? `rgba(${fw.tint}, 0.55)` : 'rgba(255, 255, 255, 0.08)'
  const glow = `rgba(${fw.tint}, ${selected ? 0.42 : 0.2})`

  return (
    <Magnet
      padding={48}
      magnetStrength={0.9}
      maxOffset={5}
      spring={{ stiffness: 200, damping: 18, mass: 0.8 }}
      wrapperClassName="w-full"
      innerClassName="w-full"
    >
      <SpotlightCard
        role="button"
        tabIndex={0}
        aria-pressed={selected}
        onClick={onSelect}
        onKeyDown={onKeyDown}
        theme="dark"
        spotlightColor={glow}
        intensity={selected ? 0.4 : 0.22}
        spotlightSize={300}
        borderGlow={selected ? 0.95 : 0.35}
        proximity={140}
        smoothing={0.22}
        ambient
        grain={0.05}
        className={cn(
          'app-card group relative w-full text-left backdrop-blur-xl',
          selected && 'shadow-glow-sm',
        )}
        style={
          {
            '--spotlight-card-surface': surface,
            '--spotlight-card-border': border,
          } as CSSProperties
        }
      >
        <div className="mb-1.5 flex items-center gap-2">
          <span className="text-[15px] font-medium text-mist-100">{fw.name}</span>
          <span className="rounded-md border border-white/10 bg-white/[.05] px-1.5 py-0.5 font-mono text-[10px] uppercase tracking-wide text-mist-400">
            {fw.tag}
          </span>
          {selected && (
            <motion.span
              layoutId="firmware-selected"
              className="ml-auto h-1.5 w-1.5 rounded-full"
              style={{
                background: `rgb(${fw.tint})`,
                boxShadow: `0 0 10px 2px rgba(${fw.tint}, 0.7)`,
              }}
            />
          )}
        </div>
        <p className="text-[12.5px] leading-relaxed text-mist-400">{fw.desc}</p>
        <p className="mt-2.5 font-mono text-[11px] text-mist-500">{fw.becomes}</p>
      </SpotlightCard>
    </Magnet>
  )
}

function LogPanel({ lines }: { lines: string[] }) {
  return (
    <div className="mono h-full overflow-y-auto rounded-xl border border-white/[.06] bg-black/40 p-3 text-mist-400">
      {lines.length === 0 && <div className="text-mist-600">等待操作…</div>}
      {lines.map((l, i) => (
        <div key={i} className="whitespace-pre-wrap break-all">
          <span className="mr-2 text-mist-600">{String(i + 1).padStart(3, '0')}</span>
          {l}
        </div>
      ))}
    </div>
  )
}

/* ------------------------------------------------------------------- app */

export default function App() {
  const f = useFlasher()
  const [selected, setSelected] = useState(1)
  const [maximized, setMaximized] = useState(false)
  const fileRef = useRef<HTMLInputElement>(null)

  const toggleMaximize = () => {
    const api = windowControls()
    if (!api) return
    if (maximized) {
      void api.restore()
      setMaximized(false)
    } else {
      void api.maximize()
      setMaximized(true)
    }
  }

  const activeStep = useMemo(() => {
    if (f.phase === 'idle') return 0
    if (f.phase === 'sdp') return 1
    if (f.phase === 'firmware') return 2
    return 3
  }, [f.phase])

  const device = f.probe?.devices[0]
  const inSdp = ['sdp_fused', 'sdp_unfused', 'sdp_unknown', 'flashloader'].includes(
    f.probe?.state ?? '',
  )
  const doneLabel =
    f.doneInfo?.state?.label ?? f.doneInfo?.becomes ?? FIRMWARES[selected - 1]?.becomes ?? ''

  return (
    <div className="no-drag relative isolate h-full overflow-hidden">
      <DotField
        pattern="grid"
        dotRadius={1.15}
        dotSpacing={24}
        gradientFrom="#4285F4"
        gradientTo="#EA4335"
        gradientAngle={135}
        glowColor="#4285F4"
        glowRadius={190}
        glowIntensity={0.85}
        baseOpacity={0.2}
        waveAmplitude={0.35}
        sparkle
        speed={0.4}
        interactive
        opacity={0.72}
        style={{ position: 'absolute', inset: 0, zIndex: 0, pointerEvents: 'none' }}
      />
      <div className="pointer-events-none absolute inset-0 z-[1] bg-ink-950/55" />

      <div className="relative z-10 flex h-full flex-col">
      <header
        onDoubleClick={toggleMaximize}
        className="pywebview-drag-region relative flex h-11 shrink-0 select-none items-center justify-between bg-gradient-to-b from-ink-950/80 via-ink-950/35 to-transparent pl-3 pr-0"
      >
        <div className="flex items-center gap-2.5">
          <img src={appMark} alt="" className="h-6 w-6 object-contain" />
          <div className="flex items-baseline gap-2">
            <span className="text-[12.5px] font-medium text-mist-200">Stadia 刷机助手</span>
            <span className="font-mono text-[9.5px] text-mist-600">v1.0.2</span>
          </div>
        </div>

        <div className="flex h-full items-center gap-2 pl-2">
          {device && (
            <span className="hidden rounded-full border border-white/[.07] bg-white/[.04] px-2.5 py-1 font-mono text-[10px] text-mist-500 sm:inline">
              {device.vid}:{device.pid}
            </span>
          )}
          <span className="hidden items-center gap-1.5 rounded-full border border-white/[.08] bg-white/[.04] px-2.5 py-1 font-mono text-[10px] text-mist-400 md:flex">
            <StatusDot
              tone={
                !f.connected
                  ? 'bad'
                  : f.phase === 'done'
                    ? 'ok'
                    : f.phase === 'error'
                      ? 'bad'
                      : f.phase === 'idle'
                        ? 'idle'
                        : 'live'
              }
            />
            {!f.connected ? '服务未连接' : f.probe?.label ?? '检测中'}
          </span>

          <div className="ml-0.5 flex h-full items-stretch">
            <button
              type="button"
              title="最小化"
              aria-label="最小化"
              onPointerDown={(e) => e.stopPropagation()}
              onClick={() => void windowControls()?.minimize()}
              className="flex h-full w-11 items-center justify-center text-mist-500 transition-colors hover:bg-white/[.07] hover:text-mist-100"
            >
              <WinIcon kind="min" />
            </button>
            <button
              type="button"
              title={maximized ? '还原' : '最大化'}
              aria-label={maximized ? '还原' : '最大化'}
              onPointerDown={(e) => e.stopPropagation()}
              onClick={toggleMaximize}
              className="flex h-full w-11 items-center justify-center text-mist-500 transition-colors hover:bg-white/[.07] hover:text-mist-100"
            >
              <WinIcon kind={maximized ? 'restore' : 'max'} />
            </button>
            <button
              type="button"
              title="关闭"
              aria-label="关闭"
              onPointerDown={(e) => e.stopPropagation()}
              onClick={() => void windowControls()?.close()}
              className="flex h-full w-11 items-center justify-center text-mist-500 transition-colors hover:bg-[#c42b1c] hover:text-white"
            >
              <WinIcon kind="close" />
            </button>
          </div>
        </div>
      </header>

      <main className="flex min-h-0 flex-1">
        <aside className="hidden w-[248px] shrink-0 flex-col justify-between border-r border-white/[.06] p-5 md:flex">
          <div>
            <div className="mb-4 font-mono text-[10px] uppercase tracking-[.18em] text-mist-600">
              流程
            </div>
            <StepRail active={activeStep} />
          </div>
          <div className="space-y-2 text-[11.5px] leading-relaxed text-mist-600">
            <p>· 全程只有烧熔丝不可逆</p>
            <p>· 刷写中不要拔线、断电</p>
            {device?.serial && <p className="font-mono text-[10.5px]">SN {device.serial}</p>}
          </div>
        </aside>

        <section className="flex min-w-0 flex-1 flex-col">
          <div className="min-h-0 flex-1 overflow-y-auto p-6">
            <AnimatePresence mode="wait">
              <motion.div
                key={f.phase}
                initial={{ opacity: 0, y: 18, scale: 0.97, filter: 'blur(7px)' }}
                animate={{ opacity: 1, y: 0, scale: 1, filter: 'blur(0px)' }}
                exit={{ opacity: 0, y: -14, scale: 0.98, filter: 'blur(5px)' }}
                transition={{ type: 'spring', stiffness: 220, damping: 24, mass: 0.85 }}
                className="mx-auto flex h-full max-w-2xl flex-col"
              >
                {f.phase === 'idle' && (
                  <div className="flex flex-1 flex-col items-center justify-center px-6 text-center">
                    <GradientText
                      colors={[
                        '#FFFFFF',
                        '#4285F4',
                        '#34A853',
                        '#FBBC04',
                        '#EA4335',
                        '#FFFFFF',
                      ]}
                      animationSpeed={7}
                      variant="linear"
                      angle={135}
                      glow={0.35}
                      className="text-balance text-[36px] font-semibold leading-[1.18] tracking-tight sm:text-[42px]"
                    >
                      把手柄插上，剩下的交给它
                    </GradientText>
                    <BlurCopy
                      text="用能传数据的 USB-C 线直插电脑本体。检测到设备后会带你一步步进 SDP、选固件、刷写。"
                      center
                      className="mx-auto mt-5 max-w-lg text-balance text-[13.5px] leading-relaxed text-mist-400"
                    />
                  </div>
                )}

                {f.phase === 'sdp' && (
                  <div className="flex flex-1 flex-col justify-start">
                    <BlurHeading
                      text="进入 SDP 模式"
                      className="text-[22px] font-semibold tracking-tight"
                    />
                    <BlurCopy
                      text="手柄有电池，必须先拔线断电，再按住 ··· 插线。三步按顺序来。"
                      className="mt-1.5 text-[13px] leading-relaxed text-mist-400"
                    />

                    <ol className="mt-5 space-y-3">
                      {UNLOCK_STEPS.map((s, i) => (
                        <li key={i}>
                          <Magnet
                            padding={36}
                            magnetStrength={0.7}
                            maxOffset={4}
                            spring={{ stiffness: 180, damping: 20, mass: 0.9 }}
                            wrapperClassName="w-full"
                            innerClassName="w-full"
                          >
                            <SpotlightCard
                              className="app-step flex items-center gap-4"
                              spotlightColor="rgba(66,133,244,.16)"
                              intensity={0.18}
                              spotlightSize={260}
                              borderGlow={0.3}
                              proximity={120}
                              ambient
                              style={{ '--spotlight-card-surface': '#101014' } as CSSProperties}
                            >
                              <img
                                src={s.img}
                                alt=""
                                className="h-[84px] w-[112px] shrink-0 rounded-lg object-cover"
                              />
                              <div className="flex min-w-0 flex-col">
                                <div className="flex items-center gap-2">
                                  <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-white/10 font-mono text-[11px]">
                                    {i + 1}
                                  </span>
                                  <span className="text-[13.5px] leading-snug text-mist-100">
                                    {s.title}
                                  </span>
                                </div>
                                <div className="mt-1 text-[11.5px] leading-relaxed text-mist-500">
                                  {s.note}
                                </div>
                              </div>
                            </SpotlightCard>
                          </Magnet>
                        </li>
                      ))}
                    </ol>

                    <div className="mt-4 flex items-center gap-3 rounded-xl border border-stadia-blue/20 bg-stadia-blue/[.06] p-2.5 pl-3.5">
                      <StatusDot tone="live" />
                      <div className="min-w-0 flex-1 font-mono text-[11.5px] text-mist-300">
                        正在等待 1FC9:0135…
                        <div className="mt-0.5 text-[11px] text-mist-500">
                          识别到会自动进入下一步，不用按键确认
                        </div>
                      </div>
                      <img
                        src={imgVerify}
                        alt=""
                        className="h-[46px] w-[61px] shrink-0 rounded-md object-cover opacity-90"
                      />
                    </div>

                    {f.driverState === 'missing' && (
                      <div className="mt-3 flex items-center justify-between gap-3 rounded-xl border border-warn/25 bg-warn/[.06] p-3">
                        <div className="min-w-0">
                          <div className="text-[12.5px] text-warn">设备打不开：缺 WinUSB 驱动</div>
                          <div className="mt-0.5 text-[11px] leading-relaxed text-mist-500">
                            没有它就无法和手柄通讯。点右边会自动以管理员权限打开 Zadig。
                          </div>
                        </div>
                        <MagButton onClick={f.installDriver}>一键装驱动</MagButton>
                      </div>
                    )}

                    {f.driverState === 'launched' && (
                      <div className="mt-3 rounded-xl border border-stadia-blue/25 bg-stadia-blue/[.06] p-3">
                        <div className="text-[12.5px] text-mist-200">
                          在 Zadig 里完成这三步，然后回来点「重新检测」
                        </div>
                        <ol className="mt-2 space-y-1.5">
                          {f.driverSteps.map((s, i) => (
                            <li key={i} className="flex gap-2 text-[11.5px] leading-relaxed text-mist-400">
                              <span className="font-mono text-mist-600">{i + 1}.</span>
                              <span>{s}</span>
                            </li>
                          ))}
                        </ol>
                        <div className="mt-2.5">
                          <MagButton variant="ghost" onClick={f.recheckDriver}>
                            我装好了，重新检测
                          </MagButton>
                        </div>
                      </div>
                    )}

                    {f.driverState === 'ok' && (
                      <div className="mt-3 flex items-center gap-2 text-[11.5px] text-ok">
                        <span>✓</span> 驱动已就绪，设备可访问
                      </div>
                    )}
                  </div>
                )}

                {f.phase === 'firmware' && (
                  <div className="flex flex-1 flex-col justify-start">
                    <BlurHeading
                      text={inSdp ? '已进入 SDP' : '选择固件'}
                      className="text-[22px] font-semibold tracking-tight"
                    />
                    <BlurCopy
                      text="不确定就选第一个。刷完可以随时改用别的。"
                      className="mt-1.5 text-[13px] text-mist-400"
                    />
                    <div className="mt-5 space-y-2.5">
                      {FIRMWARES.map((fw) => (
                        <FirmwareCard
                          key={fw.id}
                          fw={fw}
                          selected={selected === fw.id}
                          onSelect={() => setSelected(fw.id)}
                        />
                      ))}
                    </div>

                    <SpotlightCard
                      className="app-panel mt-6"
                      spotlightColor="rgba(251,188,4,.20)"
                      intensity={0.2}
                      spotlightSize={300}
                      borderGlow={0.3}
                      proximity={100}
                      ambient
                      style={{ '--spotlight-card-surface': '#0e0e13' } as CSSProperties}
                    >
                      <div className="mb-2.5 font-mono text-[10px] uppercase tracking-[.18em] text-mist-600">
                        高级 · 备份与自定义镜像
                      </div>
                      <div className="flex flex-wrap gap-2">
                        <MagButton variant="ghost" onClick={() => f.startBackup('b')}>
                          备份 App B（原厂）
                        </MagButton>
                        <MagButton variant="ghost" onClick={() => f.startBackup('a')}>
                          备份 App A
                        </MagButton>
                        <MagButton variant="ghost" onClick={() => fileRef.current?.click()}>
                          刷入本地镜像
                        </MagButton>
                        <input
                          ref={fileRef}
                          type="file"
                          accept=".bin"
                          className="hidden"
                          onChange={(e) => {
                            const picked = e.target.files?.[0]
                            if (picked) void f.uploadImage(picked)
                            e.target.value = ''
                          }}
                        />
                      </div>
                      <p className="mt-2.5 text-[11px] leading-relaxed text-mist-600">
                        备份走受限 flashloader 逐字读，约 20 分钟 / 1MB，可随时取消；
                        备份文件直接存到「下载」文件夹。刷入本地镜像会先解析分区和目标，让你确认后再写。
                      </p>
                      {f.lastBackup && (
                        <div className="mt-3 rounded-lg border border-ok/25 bg-ok/[.06] px-3 py-2 text-[11.5px] text-ok">
                          <div className="flex items-center justify-between gap-3">
                            <span>备份已保存</span>
                            <button
                              type="button"
                              onClick={() => f.openFolder(f.lastBackup!.path)}
                              className="rounded-md border border-ok/30 px-2 py-0.5 text-[11px] transition-colors hover:bg-ok/10"
                            >
                              打开所在文件夹
                            </button>
                          </div>
                          <div className="mt-1 break-all font-mono text-[10.5px] opacity-80">
                            {f.lastBackup.path}
                          </div>
                          <div className="mt-0.5 break-all font-mono text-[10px] opacity-60">
                            SHA256 {f.lastBackup.sha256}
                          </div>
                        </div>
                      )}
                    </SpotlightCard>
                  </div>
                )}

                {f.phase === 'backup' && (
                  <div className="flex flex-1 flex-col justify-center">
                    <div className="mb-1 flex items-end justify-between">
                      <BlurHeading
                        text="正在备份"
                        className="text-[22px] font-semibold tracking-tight"
                      />
                      <span className="font-mono text-[13px] text-mist-400">
                        {f.backupProgress
                          ? `${Math.round((f.backupProgress.done / Math.max(f.backupProgress.total, 1)) * 100)}%`
                          : '0%'}
                      </span>
                    </div>
                    <div className="relative mt-3 h-1.5 overflow-hidden rounded-full bg-white/10">
                      <motion.div
                        className="h-full rounded-full bg-gradient-to-r from-stadia-blue to-stadia-green"
                        animate={{
                          width: `${f.backupProgress ? (f.backupProgress.done / Math.max(f.backupProgress.total, 1)) * 100 : 0}%`,
                        }}
                        transition={{ ease: 'linear', duration: 0.3 }}
                      />
                      <div className="progress-shimmer pointer-events-none absolute inset-0" />
                    </div>
                    {f.backupProgress && (
                      <div className="mt-4 grid grid-cols-3 gap-3 font-mono text-[11.5px] text-mist-500">
                        <div>
                          <div className="text-mist-600">已读</div>
                          {fmtSize(f.backupProgress.done)}
                        </div>
                        <div>
                          <div className="text-mist-600">速度</div>
                          {f.backupProgress.rate_kb} KB/s
                        </div>
                        <div>
                          <div className="text-mist-600">剩余</div>
                          {fmtTime(f.backupProgress.eta_s)}
                        </div>
                      </div>
                    )}
                    <p className="mt-4 text-[12.5px] text-warn">
                      逐字读很慢，保持插线；中途可以取消，未完成的文件会自动删掉。
                    </p>
                  </div>
                )}

                {f.phase === 'confirm_image' && f.pendingImage && (
                  <div className="flex flex-1 flex-col justify-center">
                    <BlurHeading
                      text="确认刷入本地镜像"
                      className="text-[22px] font-semibold tracking-tight"
                    />
                    <BlurCopy
                      text="已解析镜像结构，确认无误再写入。"
                      className="mt-1.5 text-[13px] text-mist-400"
                    />
                    <div className="mt-5 space-y-0 overflow-hidden rounded-xl border border-white/[.08] bg-white/[.02] text-[12.5px]">
                      {[
                        ['文件', f.pendingImage.name],
                        ['大小', fmtSize(f.pendingImage.size)],
                        ['目标分区', `${f.pendingImage.partition}（slot ${f.pendingImage.slot}）`],
                        ['reset handler', f.pendingImage.reset_handler],
                        ['带 IVT', f.pendingImage.bootable ? '是' : '否'],
                      ].map(([k, v], i) => (
                        <div
                          key={k}
                          className={cn(
                            'flex items-center justify-between gap-4 px-3.5 py-2.5',
                            i > 0 && 'border-t border-white/[.05]',
                          )}
                        >
                          <span className="text-mist-500">{k}</span>
                          <span className="truncate font-mono text-mist-200">{v}</span>
                        </div>
                      ))}
                      <div className="flex items-center justify-between gap-4 border-t border-white/[.05] px-3.5 py-2.5">
                        <span className="text-mist-500">SHA-256</span>
                        <span className="truncate font-mono text-[11px] text-mist-400">
                          {f.pendingImage.sha256.slice(0, 24)}…
                        </span>
                      </div>
                    </div>
                    <p className="mt-3 text-[12px] leading-relaxed text-warn">
                      将写入 {f.pendingImage.partition}。如果这不是你确认过的镜像，先取消。
                    </p>
                  </div>
                )}

                {f.phase === 'flashing' && (
                  <div className="flex flex-1 flex-col justify-center">
                    <div className="mb-1 flex items-end justify-between">
                      <BlurHeading
                        text="正在刷写"
                        className="text-[22px] font-semibold tracking-tight"
                      />
                      <span className="font-mono text-[13px] text-mist-400">{f.progress}%</span>
                    </div>
                    <div className="relative mt-3 h-1.5 overflow-hidden rounded-full bg-white/10">
                      <motion.div
                        className="h-full rounded-full bg-gradient-to-r from-stadia-blue via-stadia-green to-stadia-yellow"
                        animate={{ width: `${f.progress}%` }}
                        transition={{ ease: 'easeOut', duration: 0.4 }}
                      />
                      <div className="progress-shimmer pointer-events-none absolute inset-0" />
                    </div>
                    <p className="mt-4 text-[12.5px] text-warn">
                      刷写过程中不要拔线、不要断电。
                    </p>
                  </div>
                )}

                {f.phase === 'done' && (
                  <div className="flex flex-1 flex-col items-center justify-center text-center">
                    <motion.div
                      initial={{ scale: 0.7, opacity: 0 }}
                      animate={{ scale: 1, opacity: 1 }}
                      transition={{ type: 'spring', stiffness: 260, damping: 18 }}
                      className="mb-5 flex h-16 w-16 items-center justify-center rounded-full border border-ok/30 bg-ok/10 text-2xl text-ok"
                    >
                      ✓
                    </motion.div>
                    <BlurHeading
                      text="刷写完成"
                      center
                      className="text-[24px] font-semibold tracking-tight"
                    />
                    <BlurCopy
                      text={`设备状态：${doneLabel}。按几次键、推一下摇杆确认有反应。`}
                      center
                      className="mt-2 max-w-sm text-balance text-[13px] text-mist-400"
                    />
                  </div>
                )}

                {f.phase === 'error' && (
                  <div className="flex flex-1 flex-col items-center justify-center text-center">
                    <div className="mb-5 flex h-16 w-16 items-center justify-center rounded-full border border-danger/30 bg-danger/10 text-2xl text-danger">
                      !
                    </div>
                    <BlurHeading
                      text="操作中断"
                      center
                      className="text-[22px] font-semibold tracking-tight"
                    />
                    <BlurCopy
                      text={f.error ?? ''}
                      center
                      className="mt-2 max-w-md text-balance text-[13px] leading-relaxed text-mist-400"
                    />
                    <p className="mt-2 text-[12px] text-mist-500">
                      手柄不会变砖：原厂固件仍在 App B，可重新进 SDP 再刷。
                    </p>
                  </div>
                )}
              </motion.div>
            </AnimatePresence>
          </div>

          {(f.phase === 'flashing' ||
            f.phase === 'backup' ||
            f.phase === 'done' ||
            f.phase === 'error') && (
            <div className="h-[168px] shrink-0 border-t border-white/[.06] p-4">
              <LogPanel lines={f.logs} />
            </div>
          )}

          <footer className="flex h-[68px] shrink-0 items-center justify-between border-t border-white/[.06] px-6">
            <div className="font-mono text-[11px] text-mist-600">
              {f.phase === 'idle' && (f.probe?.state === 'none' ? 'Device not found' : 'Ready')}
              {f.phase === 'sdp' && 'Waiting for SDP…'}
              {f.phase === 'firmware' && `Selected: #${selected}`}
              {f.phase === 'flashing' && 'Do not unplug…'}
              {f.phase === 'backup' && 'Reading flash…'}
              {f.phase === 'confirm_image' && 'Confirm before writing'}
              {f.phase === 'done' && 'All good'}
              {f.phase === 'error' && 'Aborted'}
            </div>
            <div className="flex gap-2">
              {f.phase === 'idle' && (
                <MagButton size="lg" onClick={f.start}>
                  开始检测
                </MagButton>
              )}
              {f.phase === 'sdp' && (
                <MagButton variant="ghost" size="lg" onClick={f.reset}>
                  重新开始
                </MagButton>
              )}
              {f.phase === 'firmware' && (
                <>
                  <MagButton variant="ghost" size="lg" onClick={f.reset}>
                    返回
                  </MagButton>
                  <MagButton size="lg" onClick={() => f.flash(selected)}>
                    开始刷写
                  </MagButton>
                </>
              )}
              {f.phase === 'backup' && (
                <MagButton variant="danger" size="lg" onClick={f.cancelTask}>
                  取消备份
                </MagButton>
              )}
              {f.phase === 'confirm_image' && f.pendingImage && (
                <>
                  <MagButton variant="ghost" size="lg" onClick={f.dismissImage}>
                    取消
                  </MagButton>
                  <MagButton
                    variant="danger"
                    size="lg"
                    onClick={() => f.flashImage(f.pendingImage!.path)}
                  >
                    确认刷入 {f.pendingImage.partition}
                  </MagButton>
                </>
              )}
              {(f.phase === 'done' || f.phase === 'error') && (
                <MagButton variant="ghost" size="lg" onClick={f.reset}>
                  {f.phase === 'done' ? '再刷一台' : '重新开始'}
                </MagButton>
              )}
            </div>
          </footer>
        </section>
      </main>
      </div>
    </div>
  )
}
