import { defineConfig } from 'vite';
export default defineConfig({server:{port:5173,strictPort:true,proxy:{'/api/profile':{target:'http://127.0.0.1:8011'},'/api/datasets':{target:'http://127.0.0.1:8012'},'/api/analytics':{target:'http://127.0.0.1:8013'}}}});
