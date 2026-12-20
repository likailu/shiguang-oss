import type { Upload, Flow } from './types'
import { repository } from './repository'
export type Evidence = {
  id: string
  reason: string
  digest?: string
  title: string
  date: string
  cost: number | null
  flow: Flow
  booked?: boolean
}
export type Candidate = {
  part: number
  parts: number
  file: string
  token: string
  page: number
  name: string
  date?: string
  merchant?: string
  order?: string
  quote?: number
  amounts?: { label: string; amount: number; flow: Flow }[]
  matches: Evidence[]
}
export type Review = { revision: number; items: Candidate[]; pending: boolean; links: Evidence[] }
export async function checkUploads(files: Upload[], exclude = '', text = '', order = '') {
  const hashes: string[] = []
  for (const file of files) {
    const buffer = await crypto.subtle.digest('SHA-256', await file.blob.arrayBuffer())
    hashes.push(Array.from(new Uint8Array(buffer), (v) => v.toString(16).padStart(2, '0')).join(''))
  }
  const matches: Evidence[] = await repository.duplicates({ hashes, exclude, text, order })
  return { matches, hashes }
}
