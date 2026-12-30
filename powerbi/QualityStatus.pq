// Create a separate blank query named QualityStatus (one row).
let
    Report = Json.Document(File.Contents(ReportPath)),
    VersionChecked = if Report[report_version] = 1 then Report
                     else error Error.Record("UnsupportedReport", "Expected report_version 1", null),
    Status = #table(
        {"Contract", "Status", "Complete", "Rows Checked", "Rows With Errors", "Error Count"},
        {{VersionChecked[contract], VersionChecked[status], VersionChecked[complete],
          VersionChecked[rows_checked], VersionChecked[rows_with_errors], VersionChecked[error_count]}}
    ),
    Typed = Table.TransformColumnTypes(Status, {
        {"Contract", type text}, {"Status", type text}, {"Complete", type logical},
        {"Rows Checked", Int64.Type}, {"Rows With Errors", Int64.Type}, {"Error Count", Int64.Type}
    })
in
    Typed
