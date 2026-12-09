# Development image: Vite dev server with hot reload.
# Production is a static build (`npm run build`), served by a static host: see docs/deployment.md.
FROM node:22-alpine

WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci

COPY . .

EXPOSE 5173
CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0"]
