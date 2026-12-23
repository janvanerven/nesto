interface AvatarProps {
  src?: string | null
  name: string
  size?: 'xs' | 'sm' | 'md' | 'lg'
  ringColor?: string
  ring?: boolean
}

const sizeMap = { xs: 'w-6 h-6 text-[10px]', sm: 'w-8 h-8 text-xs', md: 'w-10 h-10 text-sm', lg: 'w-14 h-14 text-lg' }

function getInitials(name: string): string {
  return name
    .split(' ')
    .map((n) => n[0])
    .join('')
    .toUpperCase()
    .slice(0, 2)
}

function hashColor(name: string): string {
  // Muted town tones that sit next to the sage theme; all carry white initials
  const colors = ['#516641', '#AF7142', '#3F6474', '#79263F', '#985A0C', '#205540', '#5B4B7A']
  let hash = 0
  for (const char of name) hash = char.charCodeAt(0) + ((hash << 5) - hash)
  return colors[Math.abs(hash) % colors.length]
}

export function Avatar({ src, name, size = 'md', ringColor, ring: _ring }: AvatarProps) {
  // A ring only when a caller asks for a colour (e.g. a calendar's); otherwise flat
  const ring = ringColor || hashColor(name)
  const showRing = !!ringColor

  return (
    <div
      className={`${sizeMap[size]} rounded-full flex items-center justify-center font-bold ${showRing ? 'ring-2' : ''} overflow-hidden`}
      style={showRing ? { '--tw-ring-color': ring } as React.CSSProperties : undefined}
    >
      {src ? (
        <img src={src} alt={name} className="w-full h-full object-cover" />
      ) : (
        <div
          className="w-full h-full flex items-center justify-center text-white"
          style={{ backgroundColor: ring }}
        >
          {getInitials(name)}
        </div>
      )}
    </div>
  )
}
