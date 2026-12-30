import { createRouter, createWebHashHistory, createWebHistory } from 'vue-router'
import {
  ChartColumn, Database, FileText, FlaskConical, LayoutDashboard, ScanSearch,
} from '@lucide/vue'
import Workbench from '../views/Workbench.vue'

export const sections = [
  { path: '/profile', title: '数据画像', icon: Database, tabs: ['数据预览', '字段统计', '数据分布'],
    description: '查看数据样本、各字段的完整性与取值分布。' },
  { path: '/diagnosis', title: '智能诊断', icon: ScanSearch, tabs: ['问题清单', '证据定位', '执行过程', '异常数据'],
    description: '查看数据质量问题，定位相关记录并追踪智能体的判断过程。' },
  { path: '/experiments', title: '算法实验', icon: FlaskConical, tabs: ['缺失值补全', '异常检测', '治理前后对比'],
    description: '查看算法处理结果，对比治理前后的数据变化。' },
  { path: '/evaluation', title: '实验评测', icon: ChartColumn, tabs: ['基线结果', '改进结果对比', '智能体基准评测'],
    description: '对照基线指标，评估不同方法的治理效果。' },
  { path: '/reports', title: '治理报告', icon: FileText, tabs: ['报告预览', '报告下载'],
    description: '汇总数据质量问题、处理方法与验证结果。' },
]

const home = { path: '/', title: '工作台', icon: LayoutDashboard }
export const navigation = [home, ...sections]

const router = createRouter({
  history: import.meta.env.MODE === 'offline' ? createWebHashHistory() : createWebHistory(),
  routes: [
    { path: home.path, name: home.title, component: Workbench },
    ...sections.map(section => ({
      path: section.path, name: section.title,
      component: () => import('../views/SectionPreview.vue'),
      props: { section },
    })),
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
  scrollBehavior: (_to, _from, saved) => saved ?? { top: 0 },
})

router.afterEach(to => { document.title = String(to.name) + ' · DA-Agent' })

export default router
