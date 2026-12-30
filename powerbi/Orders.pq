// Create a query named Orders if using the CSV instead of the SQL view.
// SnapshotPath must be the same immutable snapshot that the CLI checked.
// The report gate is a convenience guard, not orchestration or integrity proof.
let
    Status = QualityStatus{0},
    Source =
        if Status[Status] = "pass" and Status[Complete] = true then
            Csv.Document(File.Contents(SnapshotPath), [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv])
        else
            error Error.Record("DataQualityGate", "Latest contract validation did not pass", null),
    Headers = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),
    Selected = Table.SelectColumns(Headers, {"order_id", "line_id", "order_date", "product_id",
                                               "quantity", "unit_price_eur", "region", "is_returned"}),
    Dates = Table.TransformColumns(Selected, {{"order_date", each Date.FromText(_, [Format = "yyyy-MM-dd", Culture = "en-US"]), type date}}),
    Types = Table.TransformColumnTypes(Dates, {
        {"order_id", type text}, {"line_id", Int64.Type}, {"product_id", type text},
        {"quantity", Int64.Type}, {"unit_price_eur", Currency.Type},
        {"region", type text}, {"is_returned", type logical}
    }, "en-US")
in
    Types
