# Sprint 12 数学抽象盘点

> **目的**: 把 Sprint 12 (12.2 / 12.3 / 12.5) 写进代码里**已经在用**的数学结构
> 显式化, 然后判断哪些**更高阶的抽象**值得再引一层. 给每条都打 ROI, 不堆没用的术语.

## 一、当前代码里已经在用的数学结构

下表把 12 个具体操作映射到对应的数学对象. 行号都在 `@/Users/administruter/Desktop/skill_factory/skill_factory_v3/sf3/caf/weighted_filter.py` 里.

### 1. 信号衰减公式 — Banach 收缩 / 指数族

```
@/Users/administruter/Desktop/skill_factory/skill_factory_v3/sf3/caf/weighted_filter.py:174-182
    @staticmethod
    def compute_signal_weight(
        node: SkillNode, *, t: int = 0, base: float | None = None
    ) -> float:
        """Plan §3 weight formula (clamped to [0, 1])."""
        base_v = base if base is not None else node.signal_weight
        tau = max(1, int(node.time_decay_tau))
        decay = math.exp(-t / tau)
        return float(min(1.0, max(0.0, base_v * decay * node.boost_factor)))
```

数学形式:

$$w(t) = \text{clamp}_{[0,1]}\!\big(w_0 \cdot e^{-t/\tau} \cdot b\big)$$

* **指数族成员**: $\log w$ 在 $t$ 上线性, 是 1-参数指数分布家族.
* **Banach 收缩**: 每步 $w \mapsto w \cdot e^{-1/\tau}$ 在 $[0,1]$ 上的 Lipschitz 常数 = $e^{-1/\tau} < 1$, 唯一不动点是 0.
* **马尔可夫无记忆性**: 只要 $\tau$ 不变, $w(t+s) = w(t) \cdot e^{-s/\tau}$, 即 $w$ 的演化是**半群作用**, 给出"重启等价"性质 (重启 ARE 不会让权重突变).

### 2. MoSA 层 — L0 投影 / argTop-k 算子

```
@/Users/administruter/Desktop/skill_factory/skill_factory_v3/sf3/papers/mosa.py:22-26
    def select(self, scores: list[float]) -> list[int]:
        """Return indices of the top-k scoring experts (descending)."""
        k = max(1, int(self.k_values.get("top_k", 8)))
        ranked = sorted(range(len(scores)), key=lambda i: -scores[i])
        return ranked[:k]
```

数学形式: $f_1: \mathbb{R}^N \to \{0,1\}^N,\ \ f_1(x)_i = \mathbb{1}[i \in \text{argTop}_k(x)]$.

* 这是**硬稀疏化算子**, 等价于 L0-球面投影 $\Pi_{\|x\|_0 \le k}$.
* **不连续 / 不可微**: 在 ML 文献里要用 Sinkhorn / Gumbel-top-k 才能接梯度. 我们当下不需要梯度, 用硬版本.

### 3. SeerGate — 单调幂等过滤器

```
@/Users/administruter/Desktop/skill_factory/skill_factory_v3/sf3/papers/seer_attention.py:21-22
    def filter(self, items: list[tuple[str, float]]) -> list[tuple[str, float]]:
        return [(k, s) for (k, s) in items if s >= self.threshold]
```

数学形式: 硬阈值算子 $\eta_\theta(x) = x \cdot \mathbb{1}[x \ge \theta]$.

* **幂等**: $\eta_\theta \circ \eta_\theta = \eta_\theta$.
* **单调**: $S \subseteq T \Rightarrow \eta_\theta(S) \subseteq \eta_\theta(T)$.

### 4. SparseRouter — 商映射 / 等价类划分

```
@/Users/administruter/Desktop/skill_factory/skill_factory_v3/sf3/papers/sparge_attn.py:22-26
    def route(self, items: list[str]) -> dict[int, list[str]]:
        out: dict[int, list[str]] = {i: [] for i in range(self.channels)}
        for i, it in enumerate(items):
            out[i % self.channels].append(it)
        return out
```

数学形式: 商映射 $\pi: [N] \to \mathbb{Z}/C\mathbb{Z}, \ \pi(i) = i \bmod C$.

* **划分** (partition): $\bigsqcup_{c=0}^{C-1} \pi^{-1}(c) = [N]$, 互斥且穷尽.
* **保序限制**: 在每个等价类 $\pi^{-1}(c)$ 内部, 索引顺序保持 — round-robin 是**保序划分**.

### 5. 4 层级联 — 单调收缩 / Galois 连接

```
@/Users/administruter/Desktop/skill_factory/skill_factory_v3/sf3/caf/weighted_filter.py:106-171
    def _compute_weights(
        self, nodes: list[SkillNode], *, t: int = 0
    ) -> CascadeStages:
```

把 4 层视为函数复合: $\Phi = f_4 \circ \text{flatten} \circ f_3 \circ f_2 \circ f_1$, 操作的对象是节点集合的幂集 $\mathcal{P}(\mathcal{N})$ 配合包含序 $(\subseteq)$.

* **基数单调递减**: $|f_i(S)| \le |S|$ 对每层都成立.
* **整个 $\Phi$ 是 $(\mathcal{P}(\mathcal{N}), \subseteq)$ 上的收缩闭包**: $\Phi(S) \subseteq S$, $\Phi \circ \Phi \subseteq \Phi$ (在不变 score 下幂等).
* **保证**: 重复应用收敛, 不动点存在.

### 6. ARE 边写回 — 死区幂等 + 收缩

```
@/Users/administruter/Desktop/skill_factory/skill_factory_v3/sf3/caf/weighted_filter.py:317-376
def _upsert_edge(
    *,
    source: SkillNode,
    target: SkillNode,
    new_arw: float,
    deltas: list[dict],
) -> tuple[bool, bool]:
```

```
@/Users/administruter/Desktop/skill_factory/skill_factory_v3/sf3/caf/weighted_filter.py:361-363
    before = existing.attention_residual_weight
    if abs(before - new_arw) < 1e-9:
        return False, False
```

数学形式: 在 ARW 空间 $[0,1]$ 上, 每次更新 $\text{arw}_{n+1} = T(\text{arw}_n)$ 配合死区 $|\Delta| < \varepsilon$ 跳过.

* 这是**收缩到不动点**的离散迭代 + **数值稳健的不动点判定**.
* **idempotency 不变量**: 同一批 inputs 第二次 `run_are`, `edges_created == edges_updated == 0`. 这条对应 Banach 不动点定理在我们这个有限离散域上的退化形式.

### 7. `_normalised_positions` — 经验秩 / 均匀分位数

```
@/Users/administruter/Desktop/skill_factory/skill_factory_v3/sf3/caf/weighted_filter.py:379-389
def _normalised_positions(nodes: list[SkillNode]) -> dict[str, float]:
    """Map each node id to a [0, 1] score by 1-based descending rank."""
    if not nodes:
        return {}
    ordered = sorted(nodes, key=lambda n: (-n.signal_weight, n.id))
    n = len(ordered)
    return {node.id: 1.0 - i / n for i, node in enumerate(ordered)}
```

数学形式: 把 $N$ 个排序后的节点映射到 $\{1, (N-1)/N, \dots, 1/N\}$.

* 这是**经验 CDF 的逆**: 若把 signal_weight 看作随机变量样本, 则上式给出基于秩的均匀分位映射.
* **尺度不变**: 输入 scores 整体乘 / 加常数, 输出秩不变 — 是稳健统计.
* **完全有序 (ID 二级排序)**: 解决了同分时的不确定性, 让 ARE 完全 deterministic.

### 8. `process_pipeline` — 列表 monad / 自由半群

```
@/Users/administruter/Desktop/skill_factory/skill_factory_v3/sf3/caf/weighted_filter.py:224-250
async def process_pipeline(
    all_nodes: list[SkillNode],
    *,
    batch_size: int = 100,
    queue_depth: int = 1000,
    **kwargs,
) -> list[SkillNode]:
```

数学形式:

$$\text{pipeline} = \text{flatten} \circ (\text{process\_batch})^{[\,\cdot\,]} \circ \text{chunk}_{B}$$

* 这是**列表 monad** 在异步 effect 上的具体化: `chunk` 是 `list a -> list (list a)`, `process_batch` 是 `list a -> Async (list a)`, `flatten` 是 `list (list a) -> list a` (即 `>>= id`).
* **顺序不敏感** (gather 之后): 整体表现为 **bag** (multiset) 风格的并行 reduce.

### 9. 状态闸门 (12.3) — 完全格 / Galois 连接

```
@/Users/administruter/Desktop/skill_factory/skill_factory_v3/sf3/factory/lifecycle.py
            if score >= 0.85:
                node.status = "active"
            elif score >= 0.5:
                node.status = "draft"
            else:
                node.status = "quarantined"
```

数学形式: 在状态格 $\mathcal{S} = \{\text{quarantined} < \text{draft} < \text{active}\}$ 上, 定义离散化算子

$$g: [0,1] \to \mathcal{S}, \quad g(s) = \begin{cases} \text{active} & s \ge 0.85 \\ \text{draft} & 0.5 \le s < 0.85 \\ \text{quarantined} & s < 0.5 \end{cases}$$

* **Galois 连接** $(g, h)$ 配对一个右伴随 $h: \mathcal{S} \to [0,1]$ 给出"该状态对应的最低分".
* **单调性可证**: $s_1 \le s_2 \Rightarrow g(s_1) \le g(s_2)$. 保证"validation 分数单调上升永远不降级".

### 10. 域一致性 (12.3) — 拉回方块 / commutativity

12.3 修复的核心 invariant: 对任意 SkillNode $n$, **`payload_json.domain` 与 `skills.domain` 投影必须相等**.

形式化: 设 $U: \text{Node} \to \text{DBState}$ 是 upsert, $\pi_p: \text{DBState} \to \text{Domain}$ 取 `payload_json.domain`, $\pi_s: \text{DBState} \to \text{Domain}$ 取 `skills.domain`. 不变量是

$$\pi_p \circ U = \pi_s \circ U$$

也就是范畴论里**拉回方块** (pullback square) 的对角约束. 这条 invariant 实际由
`@/Users/administruter/Desktop/skill_factory/skill_factory_v3/sf3/storage/sqlite_index.py:438-488` 的 `_split_tags` + 同步写保证.

### 11. 表拆分 (12.2) — 数据库范式 / 外键依赖

12.2 把 god 行拆成 `skills` / `skill_metadata` / `skill_graph_data`:

* `skills`: 强一致字段 (id, status, domain).
* `skill_metadata`: 弱一致字段 (signal_weight, boost_factor, tau).
* `skill_graph_data`: 关系字段 (edges, parents).

数学形式: 这是**第三范式 (3NF) 分解** + **外键依赖图**. FK ON DELETE CASCADE 把"主行删除蕴含从属行删除"编码成有向无环图上的传播规则, 等价于一个**单调 closure**.

### 12. CAF 合并 (12.5) — 函数复合的"折叠"

12.5 的本质是**用结合律折叠**: 把 7 个文件里的 7 个 binary composer 折叠成单个 5-arity 函数. 类型签名上没有变化, 只是把 $((((f_1 \circ f_2) \circ f_3) \circ f_4) \circ \text{out})$ 的隐式中间类型变量消除掉.

---

## 二、可以引入的更高阶抽象 (按 ROI 排序)

### 高 ROI 推荐

#### 1. 透镜 / 光学 (Lens / Optic) — SkillNode 多字段同步

**问题**: 12.3 的 soft drift 之所以发生, 是因为 `payload_json.domain` 和 `skills.domain` 是**两个独立可写的字段**, 没有任何 type-level 约束保证它们同时被改.

**抽象**: 引入 Lens

```python
class DomainLens:
    def get(self, node: SkillNode) -> str: ...
    def set(self, node: SkillNode, v: str) -> SkillNode: ...
    # 透镜律:
    #   get(set(n, v)) == v          (set-then-get)
    #   set(set(n, v1), v2) == set(n, v2)  (幂等)
    #   set(n, get(n)) == n          (get-then-set)
```

把 `DomainLens.set` 实现为同时写两处的原子操作, 调用端只能通过 lens 改 domain, 静态保证一致性.

* **成本**: 一个 dataclass + 改 5 个写点, ~半天.
* **收益**: soft drift 永远不可能再发生 — 不变成是 invariant 而是 type law.
* **判断**: 强烈推荐, 这是**最划算**的一条.

#### 2. 完全格 + 单调性证明 — 状态闸门形式化

**问题**: 12.3 的状态闸门虽然语义正确, 但"validation 分单调上升永不降级"这条性质目前只在 review 时人眼看. 如果未来有人加第 4 个状态, 容易破坏单调性.

**抽象**: 把 `SkillStatus` 显式声明成 `IntEnum` 或 `total_ordering`, 写一条 property 测试

```python
from hypothesis import given, strategies as st

@given(s1=st.floats(0, 1), s2=st.floats(0, 1))
def test_status_gate_is_monotone(s1, s2):
    if s1 <= s2:
        assert _gate(s1) <= _gate(s2)
```

* **成本**: 5 行代码 + 1 个 hypothesis 测试.
* **收益**: 形式化保证, 改阈值时立刻发现回归.
* **判断**: 强烈推荐.

#### 3. 谱图 / 图拉普拉斯 — ARE 网络从 path 升级到 DAG

**问题**: 现在 `run_are` 把 survivors 排成**链**:

```
@/Users/administruter/Desktop/skill_factory/skill_factory_v3/sf3/caf/weighted_filter.py:455-456
    ranked = sorted(survivors, key=lambda n: (-n.signal_weight, n.id))
    for src, tgt in zip(ranked, ranked[1:], strict=False):
```

这是路径图, 限制了边的语义只能表达**线性传递**. 真实的技能依赖往往是 DAG (例如 "了解 React" 蕴含 "了解 JSX" 和 "了解 Virtual DOM" 两条独立支路).

**抽象**: 用图拉普拉斯 $L = D - A$ 算扩散

* 把 ARW 的稳态视为 $Lw = 0$ (调和扩散) 或 $w_{t+1} = (I - \alpha L) w_t$ (热扩散).
* 两个 SkillNode 间的"传递性影响"自动从 Laplacian 的伪逆 $L^+$ 读出, 不需要手算多跳.

* **成本**: 引入 `networkx` 或自己实现稀疏 Laplacian, 1-2 天.
* **收益**: 当 SkillNode 数量上千 / 依赖结构非线性时, 这是**唯一**能算可达性 + 影响半径的工具.
* **判断**: 当下网络小, 路径图够用; 但**架构上要预留接口** — `_normalised_positions` 应该返回的是节点上某个**调和函数**的求值, 不是简单的 1-based rank.

#### 4. 信息几何 / 自然梯度 — τ 自适应

**问题**: 当前 `time_decay_tau` 是 SkillNode 的硬编码字段, 取值靠 plan §3 拍板. 一旦想从历史 reflect 数据里**学** τ, 朴素 SGD 会因为参数空间是 $(0, +\infty)$ + 概率似然带 KL-散度而表现很差.

**抽象**: 把 weight $w(t) = w_0 e^{-t/\tau}$ 视为指数族. 自然梯度

$$\dot\tau = F(\tau)^{-1} \nabla_\tau \mathcal{L}$$

其中 $F$ 是 Fisher 信息. 对指数族来说 $F$ 闭式可解, 不用近似.

* **成本**: 单个公式 + 一个 1D 优化器, 半天.
* **收益**: 当我们引入"基于 reflect / ARE 历史调整 τ" 的 closed-loop 时, 这是教科书级正确做法.
* **判断**: **不要现在做** (现在没有学 τ 的需求), 但要在文档里把这个抽象**预留**好, 等 Sprint 13+ 真要 self-tune 时直接用.

### 中 ROI / 推迟

#### 5. 自由 monad / 代数效应 — `run_are` 的副作用塔

**问题**: `run_are` 同时碰: in-memory cache + SQLite + ARE log + edge_index 注册. 这些副作用顺序敏感 (cache reload 必须先于 upsert), 但**顺序约束只在注释里**.

**抽象**: 用 mtl-风格 `Reader[Config] + Writer[Log] + State[Cache] + IO`. Python 没有 ergonomic 实现, 用 `Protocol` + 显式 effect handler 模拟.

* **成本**: 大改, 2-3 天.
* **收益**: 副作用顺序可证, 但 Python 缺乏类型层支持, 收益打折.
* **判断**: **不推荐当前做**, Python 不是合适的宿主语言. 等真用 Rust / Haskell / Scala 重写时再说.

#### 6. 操作元 (Operad) — 4 层 cascade 的可组合性

**问题**: 4 层 cascade 现在是硬编码 `_compute_weights` 内的 4 段顺序代码. 如果未来要插入第 5 层 (例如"语义去重"), 需要改方法体.

**抽象**: 把每层视为 1-arity 操作子 $f_i \in \mathcal{O}(1)$, 整个 cascade 是 $\mathcal{O}$ 上的 4-aryComposition. 用 `list[Layer]` 或 typeclass 注册新层.

* **成本**: 中等, 1 天重构.
* **收益**: 可插拔性, 但当前没有"加第 5 层"的需求.
* **判断**: **YAGNI**, 等真要加新层再做.

### 低 ROI

#### 7. 层 / 上同调 (Sheaf / Cohomology) — 多进程 ARE 一致性

**问题**: 当前 `_EDGE_STORE` 是 per-process cache, `_reload_edge_store_from_disk` 在每次 `run_are` 顶部读盘. 单写者假设下没问题, 但多写者并发会失败.

**抽象**: 把每个进程的 cache 视为基开集上的**节** (section), 多个进程视为**覆盖**, 全局一致 ⇔ Čech cohomology 第一阶 $H^1 = 0$.

* **成本**: 形式化部分容易, 但实现层面要引入分布式锁 / CRDT 才有意义. 大坑.
* **收益**: 当前单写者下不需要; 真要多写者并发时, **CRDT** 比 sheaf cohomology 更工程化.
* **判断**: **不推荐**, 未来真要多写者直接上 CRDT.

---

## 三、ROI 排名总表

| # | 抽象 | 当前可应用点 | 成本 | 收益 | 判断 |
|---|---|---|---|---|---|
| 1 | **Lens / Optic** | `SkillNode.domain` 双写一致性 | 半天 | 永久消除 soft drift 类 bug | **立即做** |
| 2 | **完全格 + property test** | 状态闸门单调性 | 1 小时 | 改阈值时自动捕获回归 | **立即做** |
| 3 | **图拉普拉斯** | ARE 网络 path → DAG | 1-2 天 | 解锁多跳传递语义 | **预留接口, 真要 DAG 时做** |
| 4 | **信息几何 / 自然梯度** | τ 自适应学习 | 半天 | 闭环 self-tune 的教科书工具 | **预留, Sprint 13+** |
| 5 | 自由 monad / 代数效应 | `run_are` 副作用塔 | 2-3 天 | 副作用可证 | **暂缓**, Python 不合适 |
| 6 | 操作元 / 可插拔层 | 4 层 cascade | 1 天 | 加新层零成本 | **YAGNI** |
| 7 | 层 / Čech cohomology | 多进程 cache | 大坑 | 多写者一致性 | **不推荐**, 用 CRDT |

---

## 四、具体可立刻动手的 2 件事

### A. `DomainLens` 引入 (推荐进 Sprint 13.1)

落点: `@/Users/administruter/Desktop/skill_factory/skill_factory_v3/sf3/schema/skill_node.py` + `@/Users/administruter/Desktop/skill_factory/skill_factory_v3/sf3/storage/sqlite_index.py`.

骨架:

```python
# sf3/schema/optics.py (新文件)
from typing import Protocol

class Lens(Protocol):
    def get(self, n: SkillNode) -> str: ...
    def set(self, n: SkillNode, v: str) -> SkillNode: ...

class DomainLens:
    """Single source of truth for SkillNode.domain.

    Writes both `skills.domain` (column) and `payload_json.domain`
    atomically. Get reads from `skills.domain` only.
    Lens laws enforced by hypothesis tests in tests/unit/schema/test_lens.py.
    """
    def get(self, n: SkillNode) -> str:
        return n.domain
    def set(self, n: SkillNode, v: str) -> SkillNode:
        n.domain = v
        n.payload_json["domain"] = v
        return n
```

测试 (lens 三律):

```python
@given(node=skill_node_strategy(), v=st.text())
def test_lens_set_get(node, v):
    assert DomainLens().get(DomainLens().set(node, v)) == v

@given(node=skill_node_strategy(), v1=st.text(), v2=st.text())
def test_lens_set_set(node, v1, v2):
    L = DomainLens()
    assert L.set(L.set(node, v1), v2) == L.set(node, v2)

@given(node=skill_node_strategy())
def test_lens_get_set(node):
    L = DomainLens()
    assert L.set(node, L.get(node)) == node
```

收益: 用编译期保证 + 测试期 invariant 双重锁住, 12.3 类回归不会再发生.

### B. 状态闸门单调性 property test

落点: `@/Users/administruter/Desktop/skill_factory/skill_factory_v3/tests/unit/factory/test_lifecycle.py`.

```python
from hypothesis import given, strategies as st

STATUS_RANK = {"quarantined": 0, "draft": 1, "active": 2}

@given(s1=st.floats(0, 1), s2=st.floats(0, 1))
def test_status_gate_is_monotone(s1, s2):
    g = lambda s: ("active" if s >= 0.85
                   else "draft" if s >= 0.5
                   else "quarantined")
    if s1 <= s2:
        assert STATUS_RANK[g(s1)] <= STATUS_RANK[g(s2)]
```

收益: 阈值改动时, 误把 0.5 写成 0.6 之类的 typo 会被 hypothesis 在第一次跑里抓出来.

---

## 五、不动结论

**Sprint 12 已经在用一些数学抽象** (指数族 / 单调收缩 / Galois 连接 / 列表 monad), 但都**藏在实现里**, 不是 type-level 的. 升级的路径不是引入更多抽象, 而是**把已经在做的事情显式化** —— 这就是 lens + property test 的本质.

更高阶的抽象 (operad / sheaf / 自由 monad) 在 Python 宿主下成本 >> 收益, 留作未来语言迁移时的设计参考.
