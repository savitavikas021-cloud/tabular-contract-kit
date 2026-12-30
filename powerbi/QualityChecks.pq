// Create a blank query named QualityChecks. ReportPath is a Text parameter.
let
    Report = Json.Document(File.Contents(ReportPath)),
    VersionChecked = if Report[report_version] = 1 then Report
                     else error Error.Record("UnsupportedReport", "Expected report_version 1", null),
    Records = Table.FromRecords(
        VersionChecked[checks],
        type table [rule = text, column = nullable text, count = number],
        MissingField.UseNull
    ),
    Typed = Table.TransformColumnTypes(Records, {{"count", Int64.Type}})
in
    Typed
