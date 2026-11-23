(function () {
  // 记忆图谱：understanding ↔ episode 力导向图，节点选中与详情侧栏。
  // 沿用 createState() 模式；state 平铺进主 Alpine 组件 this。
  function createState() {
    return {
      graphOpen: false,
      graphAgents: [],
      graphAgent: '',
      graphData: null,
      graphNetwork: null,
      graphSelected: null,

      async openMemoryGraph() {
        this.closeDrawer();
        this.graphOpen = true;
        await this.loadMemoryGraph();
      },

      async loadMemoryGraph() {
        const url = '/api/memory-graph' + (this.graphAgent ? `?agent=${this.graphAgent}` : '');
        const res = await this.fetchJson(url);
        this.graphAgents = res.agents || [];
        if (!this.graphAgent && this.graphAgents.length) this.graphAgent = this.graphAgents[0].name;
        this.graphData = res;
        this.renderGraph();
      },

      renderGraph() {
        const container = document.getElementById('graph-container');
        if (!container || !this.graphData) return;
        const data = this.graphData;
        const nodes = new vis.DataSet((data.nodes || []).map(n => ({
          id: n.id, label: n.label, group: n.group, value: n.value,
          title: n.meta?.content_preview || n.label, meta: n.meta,
        })));
        const edges = new vis.DataSet((data.edges || []).map(e => ({ from: e.from, to: e.to })));
        const options = {
          nodes: { shape: 'dot', font: { color: '#c9a66b', size: 14 } },
          edges: { color: { color: '#3d5a80' }, arrows: { to: { enabled: true, scaleFactor: 0.5 } } },
          physics: { stabilization: true },
          groups: {
            episode: { color: { background: '#98c1d9' } },
            understanding: { color: { background: '#ee6c4d' } },
            missing_episode: { color: { background: '#6c757d' } },
          },
        };
        if (this.graphNetwork) this.graphNetwork.destroy();
        this.graphNetwork = new vis.Network(container, { nodes, edges }, options);
        this.graphNetwork.on('click', (params) => {
          if (params.nodes.length) {
            const id = params.nodes[0];
            const node = nodes.get(id);
            this.graphSelected = node ? node.meta : null;
          } else {
            this.graphSelected = null;
          }
        });
      },

      graphNodeTitle(node) {
        return (node && node.title) || '未命名';
      },
    };
  }

  window.agentGalMemoryGraph = { createState };
})();
