import { uid } from './utils.ts'
import type { Upload } from './types.ts'
export function uploads(files: FileList | File[]): Upload[] {
  const result: Upload[] = []
  for (const file of files) {
    if (file.size > 25 * 1024 * 1024) throw new Error('单个附件不能超过 25 MB')
    const type = /\.(txt|md|csv|log|json)$/i.test(file.name)
      ? 'text/plain'
      : /\.pdf$/i.test(file.name)
        ? 'application/pdf'
        : file.type ||
          (/\.(png|webp|jpe?g|bmp|gif|heic|tiff)$/i.test(file.name)
            ? 'image/' + file.name.split('.').at(-1)?.toLowerCase().replace('jpg', 'jpeg')
            : 'application/octet-stream')
    result.push({ id: uid(), name: file.name, type, size: file.size, blob: file })
  }
  return result
}
export function download(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = name
  a.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 30000)
}
