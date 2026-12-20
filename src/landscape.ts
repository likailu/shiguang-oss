export function paint(canvas: HTMLCanvasElement, dark: boolean) {
  if (canvas.hidden || !canvas.clientWidth) return
  const w = canvas.clientWidth,
    h = 245,
    res = 2,
    narrow = w < 485
  canvas.width = w * res
  canvas.height = h * res
  const ctx = canvas.getContext('2d')!
  if (!ctx) return
  ctx.scale(res, res)
  let val = 7621
  const rand = () => {
    val = (val * 16807) % 2147483647
    return val / 2147483647
  }
  function wash(x: number, y: number, x2: number, y2: number, colors: [number, string][]) {
    const g = ctx.createLinearGradient(x, y, x2, y2)
    colors.forEach(([k, c]) => g.addColorStop(k, c))
    ctx.fillStyle = g
    ctx.fillRect(0, 0, w, h)
  }
  const sunX = w * (narrow ? 0.777 : 0.715),
    sunY = narrow ? 63 : 56,
    rad = narrow ? 17 : 23
  const sky = ctx.createRadialGradient(sunX, sunY, 0, sunX, sunY, w * 0.5)
  sky.addColorStop(0, dark ? '#474e5b' : '#ffecd4')
  sky.addColorStop(0.48, dark ? '#283e43' : '#f5f5ea')
  sky.addColorStop(1, dark ? '#1c2f32' : '#e7f2ef')
  ctx.fillStyle = sky
  ctx.fillRect(0, 0, w, h)
  ctx.fillStyle = dark ? '#f1edcd' : '#f5b26f'
  ctx.beginPath()
  ctx.ellipse(sunX, sunY, rad, (rad * h) / canvas.clientHeight, 0, 0, Math.PI * 2)
  ctx.fill()
  for (let i = 0; i < 80; i++) {
    ctx.fillStyle = dark ? '#eaffff10' : '#ffffff31'
    const y = 40 + rand() * 76,
      x = rand() * w
    ctx.beginPath()
    ctx.ellipse(x, y, 12 + rand() * 79, 0.3 + rand() * 1.1, 0, 0, Math.PI * 2)
    ctx.fill()
  }
  function pine(x: number, y: number, size: number, col: string) {
    ctx.fillStyle = col
    ctx.beginPath()
    ctx.moveTo(x, y - size)
    for (let i = 1; i < 9; i++) {
      const width = size * (0.038 + 0.015 * i) * (0.68 + rand() * 0.51)
      ctx.lineTo(x - width, y - size + i * size * 0.12)
      ctx.lineTo(x - width * 0.15, y - size + (i - 0.98) * size * 0.12)
    }
    ctx.lineTo(x, y + 1)
    for (let i = 8; i >= 1; i--) {
      const width = size * (0.038 + 0.015 * i) * (0.65 + rand() * 0.55)
      ctx.lineTo(x + width, y - size + i * size * 0.12)
      ctx.lineTo(x + width * 0.11, y - size + (i - 0.98) * size * 0.12)
    }
    ctx.fill()
  }
  function ridge(points: [number, number][], col: string, amp: number, trees: number) {
    const heights: number[] = []
    let j = 0,
      z = 0
    for (let x = 0; x <= w; x++) {
      const u = x / w
      while (j < points.length - 2 && u > points[j + 1][0]) j++
      const [x1, y1] = points[j],
        [x2, y2] = points[j + 1]
      z = z * 0.76 + (rand() - 0.5) * amp * 0.36
      const a = (u - x1) / (x2 - x1)
      const y =
        y1 +
        (y2 - y1) * a +
        (Math.sin(65 * u) + 0.45 * Math.sin(190 * u) + 0.23 * Math.sin(370 * u)) * amp +
        z
      heights.push(y)
    }
    ctx.beginPath()
    ctx.moveTo(0, h)
    heights.forEach((y, x) => ctx.lineTo(x, y))
    ctx.lineTo(w, h)
    ctx.closePath()
    const shade = ctx.createLinearGradient(0, 72, 0, 181)
    shade.addColorStop(0, col)
    shade.addColorStop(0.69, col + 'dd')
    shade.addColorStop(1, col + '2a')
    ctx.fillStyle = shade
    ctx.fill()
    if (trees)
      for (let x = 0; x < w; x += 1 + Math.floor(rand() * 3)) {
        const scale = (0.19 + 0.81 * Math.pow(rand(), 2)) * (0.66 + Math.sin(x / 23) * 0.22)
        pine(x, heights[x] + 2, trees * scale, col)
      }
  }
  ridge(
    [
      [0, 165],
      [0.33, 115],
      [0.45, 86],
      [0.53, 93],
      [0.61, 76],
      [0.69, 96],
      [0.77, 88],
      [0.85, 64],
      [0.91, 82],
      [1, 52],
    ],
    dark ? '#44565b' : '#d4dfd5',
    2.7,
    0
  )
  ridge(
    [
      [0, 190],
      [0.31, 137],
      [0.49, 93],
      [0.58, 116],
      [0.71, 100],
      [0.79, 85],
      [0.84, 91],
      [0.93, 69],
      [1, 86],
    ],
    dark ? '#3e5457' : '#b4cec3',
    3,
    0
  )
  ridge(
    [
      [0, 201],
      [0.33, 139],
      [0.43, 114],
      [0.55, 107],
      [0.66, 128],
      [0.77, 103],
      [0.82, 101],
      [0.92, 84],
      [1, 71],
    ],
    dark ? '#315052' : '#8cb8ad',
    2.1,
    6
  )
  ridge(
    [
      [0, 220],
      [0.35, 157],
      [0.51, 134],
      [0.57, 122],
      [0.69, 143],
      [0.82, 122],
      [0.94, 89],
      [1, 92],
    ],
    dark ? '#274447' : '#689d94',
    2.7,
    15
  )
  ridge(
    [
      [0, 205],
      [0.43, 168],
      [0.62, 144],
      [0.74, 151],
      [0.83, 132],
      [0.93, 119],
      [1, 91],
    ],
    dark ? '#193739' : '#387968',
    1.6,
    27
  )
  for (let x = w - 2; x > w * 0.84; x -= 5 + rand() * 10)
    pine(x, 133 + (w - x) * 0.19, 15 + rand() * 39, dark ? '#163235' : '#306c5d')
  ctx.strokeStyle = dark ? '#c3cbbc' : '#627e75'
  ctx.lineCap = 'round'
  ctx.lineWidth = 1.2
  for (const [xx, yy, s] of [
    [0.53, 52, 4],
    [0.565, 48, 5],
    [0.601, 60, 3.2],
    [0.51, 64, 2.7],
    [0.83, 39, 3.8],
  ]) {
    const x = w * xx
    ctx.beginPath()
    ctx.moveTo(x - s, yy - s * 0.39)
    ctx.quadraticCurveTo(x - s * 0.39, yy - s * 0.4, x, yy)
    ctx.quadraticCurveTo(x + s * 0.3, yy - s * 0.5, x + s, yy - s * 0.65)
    ctx.stroke()
  }
  const image = ctx.getImageData(0, 0, w * res, h * res)
  for (let i = 0; i < image.data.length; i += 4) {
    const g = (rand() - 0.5) * 14
    for (let j = 0; j < 3; j++) image.data[i + j] += g
  }
  ctx.putImageData(image, 0, 0)
  ctx.globalCompositeOperation = 'destination-in'
  wash(0, 0, w, 0, [
    [0, '#0000'],
    [narrow ? 0.39 : 0.18, '#0002'],
    [narrow ? 0.65 : 0.45, narrow ? '#0003' : '#000a'],
    [narrow ? 0.86 : 0.66, '#000'],
    [1, '#000'],
  ])
  wash(0, 0, 0, h, [
    [0, '#000'],
    [0.54, '#000'],
    [0.8, '#0003'],
    [1, '#0000'],
  ])
  ctx.globalCompositeOperation = 'source-over'
}
