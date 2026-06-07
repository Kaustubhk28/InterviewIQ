# ==============================================================================
# InterviewIQ Frontend — Multi-stage Dockerfile
#
# Stage 1 (builder): Installs npm deps and builds static files
# Stage 2 (runtime): Serves built files via nginx
#
# For DEVELOPMENT, docker-compose overrides this to run `npm run dev` instead,
# giving you hot-reload. This Dockerfile is for production-like builds.
# ==============================================================================

# --- Stage 1: Build ---
FROM node:20-alpine AS builder

WORKDIR /build

COPY package.json package-lock.json* ./
RUN npm install

COPY . .
RUN npm run build


# --- Stage 2: Serve with nginx ---
FROM nginx:alpine AS runtime

# Copy built files from builder
COPY --from=builder /build/dist /usr/share/nginx/html

# Custom nginx config to proxy /api to backend
COPY nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 80

CMD ["nginx", "-g", "daemon off;"]
