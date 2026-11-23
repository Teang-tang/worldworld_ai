(function () {
  // 对话主流程：消息渲染、场景状态、发送与 SSE 流式生命周期、历史分页。
  // 沿用 createState() 模式；state 平铺进主 Alpine 组件 this，通过 this 互访。
  function createState() {
    return {
      observeMode: false,
      characterCount: 0,
      messages: [],
      choices: [],
      draft: '',
      oldestLoadedTurn: null,
      loadingOlder: false,
      scene: { time: '', scene: '', focus: '' },
      activeStreamController: null,

      renderMarkdown(text) {
        try {
          return marked.parse(text || '');
        } catch (e) {
          return (text || '').replace(/</g, '&lt;');
        }
      },

      decorate(m) {
        return { key: `${m.role}-${m.turn}-${Math.random().toString(36).slice(2, 8)}`, ...m };
      },

      async startNewGame(storyId) {
        this.storyModalOpen = false;
        this.busy = true;
        const res = await this.fetchJson('/api/new_game', {
          method: 'POST',
          body: JSON.stringify({ story_id: storyId }),
        });
        this.busy = false;
        this.messages = [];
        if (res.opening) {
          this.messages.push(this.decorate({ role: 'narrator', author: '旁白', content: res.opening, turn: 1 }));
        }
        this.choices = res.choices || [];
        this.scene = res.scene_status || this.scene;
        this.oldestLoadedTurn = 1;
        this.setNotice('已开始新的江湖旅程', 'success');
        await this.fetchCharacters();
      },

      async continueGame(recent, choices) {
        this.messages = (recent || []).map(m => this.decorate(m));
        this.choices = choices || [];
        if (this.messages.length) {
          this.oldestLoadedTurn = Math.min(...this.messages.map(m => m.turn));
        }
      },

      async submit() {
        const text = this.draft.trim();
        if (!text || this.busy) return;
        this.draft = '';
        await this.sendMessage(text);
      },

      async sendMessage(text) {
        this.busy = true;
        this.choices = [];
        this.messages.push(this.decorate({ role: 'player', author: '你', content: text, turn: this.oldestLoadedTurn || 1 }));

        const resp = await fetch('/api/chat', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ message: text, mode: this.observeMode ? 'observe' : 'participate' }),
        });
        const reader = resp.body.getReader();
        const decoder = new TextDecoder();
        let buf = '';
        while (true) {
          const { done, value } = await reader.read();
          if (done) break;
          buf += decoder.decode(value, { stream: true });
          let idx;
          while ((idx = buf.indexOf('\n\n')) !== -1) {
            const chunk = buf.slice(0, idx);
            buf = buf.slice(idx + 2);
            const line = chunk.trim();
            if (line.startsWith('data: ')) this.handleStreamEvent(JSON.parse(line.slice(6)));
          }
        }
        this.busy = false;
        this.scrollBottom();
        await this.fetchCharacters();
      },

      handleStreamEvent(ev) {
        if (ev.type === 'narrator') {
          this.messages.push(this.decorate({ role: 'narrator', author: '旁白', content: ev.content, turn: this.oldestLoadedTurn }));
          this.scene = { ...this.scene, ...this.sceneFromPayload(ev.payload) };
        } else if (ev.type === 'agent') {
          this.messages.push(this.decorate({ role: 'agent', author: ev.author, content: ev.content, turn: this.oldestLoadedTurn }));
        } else if (ev.type === 'system') {
          this.setNotice('新角色登场：' + ev.name, 'success');
        } else if (ev.type === 'choices') {
          this.choices = ev.choices || [];
        } else if (ev.type === 'done') {
          if (ev.consolidating) this.pollConsolidation();
        }
        this.scrollBottom();
      },

      sceneFromPayload(payload) {
        if (!payload) return {};
        return {
          time: payload.date ? `${payload.date} ${payload.time}` : '',
          scene: payload.location || '',
        };
      },

      async pollConsolidation() {
        let guard = 0;
        while (guard++ < 60) {
          await new Promise(r => setTimeout(r, 1500));
          const res = await this.fetchJson('/api/status');
          if (res.scene_status) this.scene = { ...this.scene, ...res.scene_status };
          if (res.new_episodes) {
            for (const ep of res.new_episodes) this.setNotice(`${ep.display_name} 新增记忆：${ep.title}`, 'success');
          }
          if (!res.consolidating) break;
        }
      },

      scrollBottom() {
        const el = document.getElementById('messages');
        if (el) el.scrollTop = el.scrollHeight;
      },

      async onScroll() {
        const el = document.getElementById('messages');
        if (!el || el.scrollTop > 60 || this.loadingOlder || !this.oldestLoadedTurn) return;
        this.loadingOlder = true;
        const res = await this.fetchJson(`/api/history?before_turn=${this.oldestLoadedTurn}&limit=30`);
        const older = (res.messages || []).map(m => this.decorate(m));
        if (older.length) {
          this.messages = [...older, ...this.messages];
          this.oldestLoadedTurn = Math.min(...older.map(m => m.turn));
        }
        this.loadingOlder = false;
      },

      async jumpTo(turn) {
        this.closeDrawer();
        const res = await this.fetchJson(`/api/history?before_turn=${turn + 1}&limit=50`);
        this.messages = (res.messages || []).map(m => this.decorate(m));
        if (this.messages.length) this.oldestLoadedTurn = Math.min(...this.messages.map(m => m.turn));
        this.scrollBottom();
      },
    };
  }

  window.agentGalChat = { createState };
})();
