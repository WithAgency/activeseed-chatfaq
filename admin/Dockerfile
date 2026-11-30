FROM modelw/base:2026.10 AS chatfaq-widget-builder

ARG CHATFAQ_WIDGET_ARCHIVE=https://github.com/ChatFAQ/ChatFAQ/archive/f38fcb4d3ad6a387fc23bdc5ac84e2a1fd9fb132.zip
RUN python -c "from io import BytesIO; from pathlib import Path; from urllib.request import urlopen; from zipfile import ZipFile; import shutil; root = Path('/tmp/chatfaq'); root.mkdir(); ZipFile(BytesIO(urlopen('${CHATFAQ_WIDGET_ARCHIVE}').read())).extractall(root); shutil.copytree(next(root.iterdir()) / 'widget', Path('/code/widget'))"

WORKDIR /code/widget
RUN CI=true pnpm install --frozen-lockfile --ignore-scripts \
    && CI=true pnpm run package


FROM modelw/base:2026.10

COPY --chown=user .npmrc package.json pnpm-lock.yaml pnpm-workspace.yaml ./

RUN modelw-docker install

COPY --from=chatfaq-widget-builder --chown=user /code/widget/dist /tmp/chatfaq-widget-dist
RUN cp -R /tmp/chatfaq-widget-dist node_modules/chatfaq-widget/dist \
    && test -s node_modules/chatfaq-widget/dist/chatfaq-widget.mjs \
    && test -s node_modules/chatfaq-widget/dist/chatfaq-widget.umd.js

COPY --chown=user . .

ARG NUXT_API_URL
ENV NUXT_API_URL=$NUXT_API_URL
ARG NUXT_PROXY_OPTIONS_TARGET
ENV NUXT_PROXY_OPTIONS_TARGET=$NUXT_PROXY_OPTIONS_TARGET
ARG NUXT_PUBLIC_CHATFAQ_WS
ENV NUXT_PUBLIC_CHATFAQ_WS=$NUXT_PUBLIC_CHATFAQ_WS

RUN modelw-docker build

CMD ["modelw-docker", "serve"]
