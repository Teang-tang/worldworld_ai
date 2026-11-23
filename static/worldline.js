(function () {
  // 世界线视图：存档分支树、读档与存档 CRUD。
  // 沿用 createState() 模式；state 平铺进主 Alpine 组件 this。
  function createState() {
    return {
      saves: [],
      worlds: [],
      isSaving: false,
      worldlineOpen: false,

      async saveGame() {
        this.isSaving = true;
        const res = await this.fetchJson('/api/save', { method: 'POST' });
        this.isSaving = false;
        if (res.ok) this.setNotice('存档成功', 'success');
        else this.setNotice('存档失败：' + (res.detail || '未知错误'), 'error');
      },

      async openWorldline() {
        this.closeDrawer();
        this.worldlineOpen = true;
        await this.refreshSaves();
      },

      async refreshSaves() {
        const res = await this.fetchJson('/api/saves');
        this.worlds = res.worlds || [];
        this.currentSaveId = res.current_save_id || '';
      },

      async loadSave(filename) {
        if (!confirm('读档将覆盖当前进度，确定？')) return;
        this.worldlineOpen = false;
        const res = await this.fetchJson('/api/load', {
          method: 'POST',
          body: JSON.stringify({ filename }),
        });
        if (res.ok) {
          this.continueGame(res.recent, res.last_choices);
          this.scene = res.scene_status || this.scene;
          await this.fetchCharacters();
          this.setNotice('读档成功', 'success');
        } else {
          this.setNotice('读档失败', 'error');
        }
      },

      async deleteSave(filename) {
        if (!confirm('确定删除该存档？')) return;
        await this.fetchJson(`/api/save/${filename}`, { method: 'DELETE' });
        this.setNotice('已删除', 'success');
        await this.refreshSaves();
      },

      flattenNodes(world) {
        const out = [];
        const walk = (nodes, depth) => {
          for (const n of nodes || []) {
            out.push({ ...n, depth });
            walk(n.children, depth + 1);
          }
        };
        walk(world.roots, 0);
        return out;
      },
    };
  }

  window.agentGalWorldline = { createState };
})();
