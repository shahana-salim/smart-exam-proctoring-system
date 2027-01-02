import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'
import { cpSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

// The classic worker loads the WASM glue with importScripts, outside Vite's module graph.
const vision = fileURLToPath(new URL('./node_modules/@mediapipe/tasks-vision/', import.meta.url))
const target = fileURLToPath(new URL('./public/vision/', import.meta.url))
cpSync(vision + 'wasm', target, { recursive: true })
cpSync(vision + 'vision_bundle.mjs', target + 'vision_bundle.mjs')

export default defineConfig({
  plugins: [react()],
})
