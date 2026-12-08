import adapter from '@sveltejs/adapter-node';
import { sveltekit } from '@sveltejs/kit/vite';
import { defineConfig } from 'vite';

export default defineConfig({
	plugins: [
		sveltekit({
			// adapter-node 用于 Node.js 环境部署
			adapter: adapter(),
			paths: { base: '/ar', relative: false }
		})
	],
	server: {
		// 代理 API 请求到后端
		proxy: {
			'/api': {
				target: 'http://localhost:8001',
				changeOrigin: true,
			}
		}
	}
});
