FROM node:24-bookworm-slim AS build
WORKDIR /workspace
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend ./
RUN npm run format:check && npm run build && npm test

FROM build AS browser-tests
RUN npx playwright install --with-deps chromium
ENV CI=1
CMD ["npm", "run", "test:e2e"]

FROM nginx:stable-alpine AS runtime
COPY frontend/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /workspace/dist /usr/share/nginx/html
EXPOSE 8080
