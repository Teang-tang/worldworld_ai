(function () {
  // 历史检索与游戏内日期跳转：搜索框/日期菜单的开合、定位与查询。
  // 沿用 createState() 模式；state 平铺进主 Alpine 组件 this。
  function createState() {
    return {
      gameDates: [],
      gameDatesLoaded: false,
      searchQuery: '',
      searchResults: [],
      searchLoading: false,
      historySearchOpen: false,
      dateMenuOpen: false,

      async ensureGameDates() {
        if (this.gameDatesLoaded) return;
        const res = await this.fetchJson('/api/history/dates');
        this.gameDates = res.anchors || [];
        this.gameDatesLoaded = true;
      },

      async toggleSearch() {
        this.historySearchOpen = !this.historySearchOpen;
        if (this.historySearchOpen) this.closeDrawer();
      },

      async toggleDateMenu() {
        this.dateMenuOpen = !this.dateMenuOpen;
        if (this.dateMenuOpen) await this.ensureGameDates();
      },

      async doSearch() {
        if (!this.searchQuery.trim()) return;
        this.searchLoading = true;
        const res = await this.fetchJson(`/api/history/search?q=${encodeURIComponent(this.searchQuery)}&limit=50`);
        this.searchResults = (res.messages || []).map(m => this.decorate(m));
        this.searchLoading = false;
      },
    };
  }

  window.agentGalSearch = { createState };
})();
