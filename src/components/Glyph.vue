<script setup lang="ts">
import {
  House,
  Wallet,
  BriefcaseBusiness,
  BookOpen,
  Activity,
  Folder,
  Users,
  MapPin,
  Wrench,
  Coffee,
  File,
  Tags,
  type LucideIcon,
} from 'lucide-vue-next'
defineProps<{ name?: string }>()
const icons: Record<string, LucideIcon> = {
  home: House,
  wallet: Wallet,
  work: BriefcaseBusiness,
  book: BookOpen,
  run: Activity,
  folder: Folder,
  people: Users,
  pin: MapPin,
  repair: Wrench,
  coffee: Coffee,
  file: File,
}
</script>
<template><component :is="icons[name || ''] || Tags" /></template>
