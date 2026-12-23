import SwiftUI

extension WorkspaceStore {
    func latestPaperMark(_ position: PaperChartPosition) -> Decimal? {
        #if DEBUG
        if ProcessInfo.processInfo.environment["SPIKE_ORDER_FIXTURE"] == "1" { return nil }
        #endif
        let repo = activeTab.repo
        guard repo.activeSymbol == position.symbol,
              repo.hasLiveUpdate, !repo.isPaused, let time = repo.lastSuccessfulUpdateAt,
              time.timeIntervalSince1970 >= position.quotedAt, time.timeIntervalSinceNow >= -15,
              let price = repo.livePrice, price.isFinite, price > 0 else { return nil }
        return Decimal(price)
    }
}

extension DesktopCandleCanvas {
    var activePaperChart: PaperChartSession? {
        guard let store = tradeWorkspace, let context = store.paperChartContext,
              context == store.paperChart.context, context.symbol == symbol, period == context.period,
              replayPayload == nil, !isBarReplayActive, !isReplayPicking, replayCutoffTime == nil else { return nil }
        return store.paperChart
    }

    private func paperHit(_ point: CGPoint, mapper: ChartCoordinateMapper) -> PaperChartLayout.Row? {
        guard tradeWorkspace?.showTradeLevels == true, activeTool == .select, let session = activePaperChart,
              !session.amending, !session.sendingLive, session.liveReview == nil, session.amendment == nil,
              tradeWorkspace?.hasModalOverlayOpen == false,
              tradeWorkspace?.orderSession?.busy != true, tradeWorkspace?.orderSession?.review == nil,
              tradeWorkspace?.orderSession?.intent == nil,
              let position = session.position, session.saving == nil, session.fresh(position) else { return nil }
        let layout = PaperChartLayout(position, mapper: mapper, topInset: paperTopInset, pointer: point)
        if session.showAll || layout.rows.contains(where: { !$0.inRange }),
           let cost = layout.rows.first(where: { $0.id == .entry && $0.rect.contains(point) }) {
            return cost
        }
        guard session.context?.account.isPaper == true || session.liveWritable,
              let row = layout.hit(point) else { return nil }
        // Labels have their own hit area. Elsewhere preserve existing alerts
        // and drawing handles where they coincide with a dashed price line.
        if !row.rect.contains(point) {
            if DrawingHitTest.hitTestPriceAlert(point: point, alerts: priceAlerts, mapper: mapper) != nil { return nil }
            if config.wrappedValue.showDrawings && !drawingsLocked,
               DrawingHitTest.hitTest(point: point, drawings: drawings, mapper: mapper) != nil { return nil }
        }
        return row
    }

    func updatePaperHover(at point: CGPoint, mapper: ChartCoordinateMapper) {
        guard let session = activePaperChart, session.drag == nil else { return }
        let hovered = paperHit(point, mapper: mapper)?.id
        if session.hover != hovered { session.hover = hovered }
    }

    func beginPaperDrag(at point: CGPoint, mapper: ChartCoordinateMapper) -> Bool {
        guard let row = paperHit(point, mapper: mapper), let session = activePaperChart,
              let position = session.position else { return false }
        if row.id == .entry {
            session.showAll.toggle()
            controller.resetAutoScale()
            session.hover = nil
            return true
        }
        controller.glide = nil
        session.hover = row.id
        session.drag = PaperChartDrag(row: row, point: point, position: position)
        return true
    }

    func finishPaperDrag(at point: CGPoint, metrics: ChartLayoutMetrics) {
        guard let store = tradeWorkspace, let session = activePaperChart, var drag = session.drag else { return }
        session.cancelDrag()
        guard store.showTradeLevels, let source = session.context, let position = session.position,
              position.id == drag.id, position.revision == drag.revision, activeTool == .select,
              let mapper = buildMapper(metrics: metrics, rightOffset: controller.rightOffsetBars) else { return }
        drag.update(point, mapper: mapper, position: position)
        guard !drag.outside, drag.preview != position.price(drag.level) else { return }
        if let reason = position.reason(drag.level, price: drag.preview) {
            store.showToast(reason)
            return
        }
        if !source.account.isPaper {
            do { try session.stageLive(drag) } catch { store.showToast(error.localizedDescription) }
            return
        }
        guard let edit = PaperProtectionEdit(position: position, level: drag.level, price: drag.preview) else { return }
        Task { @MainActor in
            guard source == store.paperChartContext else { return }
            if let notice = await session.apply(edit, level: drag.level, in: source), source == store.paperChartContext {
                store.showToast(notice)
                if let order = store.orderSession, order.account?.isPaper == true {
                    if order.review != nil { order.edit() }
                    await order.refresh()
                }
            }
        }
    }
}
