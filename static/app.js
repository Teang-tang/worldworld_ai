/* AgentCosplayer 前端主组件（Alpine.js）
 * 各功能模块（chat / worldline / search / memory_graph）各自暴露 createState()，
 * 在此平铺合并进同一个 Alpine 组件 this。
 */
marked.setOptions({ breaks: true, gfm: true });

document.addEventListener('alpine:init', () => {
  Alpine.data('agentGalApp', () => ({
    // 核心状态
    busy: false,
    noticeText: '',
    noticeTone: '',
    noticeTimer: null,
    storyModalOpen: false,
    stories: [],
    characters: [],
    charactersLoading: false,
    drawerOpen: false,

    // 合并各功能模块的 state / 方法
    ...window.agentGalMemoryGraph.createState(),
    ...window.agentGalWorldline.createState(),
    ...window.agentGalSearch.createState(),
    ...window.agentGalChat.createState(),

    async init() {
      try {
        const storiesResponse = await this.fetchJson('/api/stories');
        this.stories = storiesResponse.stories || [];
      } catch (error) {
        this.setNotice('故事列表加载失败。', 'error');
      }

      try {
        const initState = await this.fetchJson('/api/init');
        this.characterCount = initState.character_count || 0;
        if (initState.has_save) {
          this.scene = initState.scene_status || this.scene;
          this.continueGame(initState.recent, initState.last_choices);
        } else {
          this.storyModalOpen = true;
        }
      } catch (error) {
        this.setNotice('初始化失败，部分功能可能暂时不可用。', 'error');
        this.storyModalOpen = true;
      }

      await this.refreshSaves();
      await this.fetchCharacters();
    },

    async fetchJson(url, options = {}) {
      const opts = { ...options };
      if (opts.body && typeof opts.body === 'string') {
        opts.headers = { 'Content-Type': 'application/json', ...(opts.headers || {}) };
      }
      const resp = await fetch(url, opts);
      return resp.json();
    },

    setNotice(text, tone = '') {
      this.noticeText = text;
      this.noticeTone = tone;
      clearTimeout(this.noticeTimer);
      this.noticeTimer = setTimeout(() => { this.noticeText = ''; }, 2600);
    },

    closeDrawer() {
      this.drawerOpen = false;
    },

    closeAll() {
      this.closeDrawer();
      this.historySearchOpen = false;
      this.dateMenuOpen = false;
      this.worldlineOpen = false;
      this.graphOpen = false;
    },

    toggleCharacters() {
      this.drawerOpen = !this.drawerOpen;
      if (this.drawerOpen) this.fetchCharacters();
    },

    async fetchCharacters() {
      this.charactersLoading = true;
      try {
        const res = await this.fetchJson('/api/characters');
        this.characters = res.characters || [];
      } finally {
        this.charactersLoading = false;
      }
    },
  }));
});
