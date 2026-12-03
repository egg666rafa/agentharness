import {defineConfig} from 'vite';
import vue from '@vitejs/plugin-vue';
export default defineConfig({base:'/workbench/',plugins:[vue()],build:{outDir:'dist'}});