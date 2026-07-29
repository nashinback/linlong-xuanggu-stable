from pathlib import Path
p = Path("frontend/src/App.tsx")
c = p.read_text(encoding="utf-8")
marker_start = "          <div\n            style={{\n              marginBottom: 16,\n              padding: 12,\n              border: theme === \"dark\" ? \"1px solid #1565c0\""
marker_end = "          <div\n            style={{\n              marginBottom: 16,\n              padding: 12,\n              borderRadius: 6,\n              border: theme === \"dark\" ? \"1px solid #2e7d32\""
i0 = c.find(marker_start)
i1 = c.find(marker_end)
assert i0 >= 0 and i1 > i0, (i0, i1)
replacement = """          <GreenToRedSatPanel
            theme={theme}
            dim={dim}
            muted={muted}
            running={running}
            batchProgress={batchProgress}
            scanBatchSize={scanBatchSize}
            onScanBatchSizeChange={setScanBatchSize}
            greenSatUniverse={greenSatUniverse}
            onGreenSatUniverseChange={setGreenSatUniverse}
            onRunFinvizSingle={() => void runGreenToRedSatScan()}
            onRunFinvizBatched={() => void runBatchedGreenToRedSatScan()}
            onRunUniverseBatched={() => void runBatchedGreenToRedSatUniverseScan()}
            greenToRedSatHits={greenToRedSatHits}
            grsPartialRows={grsPartialRows}
            grsGreenToRedList={grsGreenToRedList}
            grsSatHotList={grsSatHotList}
            grsSatAppearedList={grsSatAppearedList}
            lastScanMeta={lastScanMeta}
            onExportHits={exportGreenToRedSatCsv}
            onExportPartial={exportGrsPartialCsv}
            onGotoChart={gotoStockChart}
          />

"""
c2 = c[:i0] + replacement + c[i1:]
log_start = c2.find("          <p style={{ marginTop: 16, fontWeight: 600, fontSize: 14 }}>事件日志")
log_end = c2.find("          </pre>", log_start) + len("          </pre>")
c3 = c2[:log_start] + "          <ScanEventLog lines={lines} />\n" + c2[log_end:]
p.write_text(c3, encoding="utf-8")
print("ok", i0, i1)
