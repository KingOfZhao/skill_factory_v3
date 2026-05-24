# Capability Regression Timeline

## 垂直玉米姿态识别 (Pose 4 关键点)
- **id**: `SK-CAP-POSE-VERTICAL`
- **user described**: 早期能标注垂直玉米
- **historical best**: 0.898 at `SK-CORN-POSE-V5`
- **regressed at**: `SK-CORN-POSE-V6`

## 纯真实分布 Det mAP50 (clean val)
- **id**: `SK-CAP-DET-CLEAN`
- **user described**: Det 真实分布精度
- **historical best**: 0.559 at `SK-CORN-DET-TWO-STAGE`
- **regressed at**: `SK-CORN-DET-V8J`

## 密集场景召回
- **id**: `SK-CAP-DENSE-RECALL`
- **user described**: 5 根紧密玉米检出 ≥ 4 根
- **historical best**: 0.786 at `SK-CORN-DET-TWO-STAGE`
- **regressed at**: `SK-CORN-DET-V8J`

## 前后端方向判断
- **id**: `SK-CAP-DIRECTION`
- **user described**: 窄端=前 宽端=后
- **historical best**: 0.191 at `SK-CORN-DET-TWO-STAGE`
- **regressed at**: `SK-CORN-DET-V8J`

## 完全离线部署能力
- **id**: `SK-CAP-OFFLINE-DEPLOY`
- **user described**: 不依赖任何外部 API
- **historical best**: 1.000 at `SK-CORN-DET-V8J`
- **regressed at**: `never`
