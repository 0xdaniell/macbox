import Foundation
#if SWIFT_PACKAGE
import DocumentIndex
#endif

func index(_ input: URL) throws {
    let text = try String(contentsOf: input, encoding: .utf8)
    let document = DocumentIndex(text, version: revision())
    FileHandle.standardOutput.write(try JSONEncoder().encode(document))
}

do {
    guard CommandLine.arguments.count == 2 else { exit(2) }
    if CommandLine.arguments[1] == "--metal" {
        #if os(macOS)
        try render()
        #else
        exit(1)
        #endif
    } else {
        try index(URL(fileURLWithPath: CommandLine.arguments[1]))
    }
} catch {
    FileHandle.standardError.write(Data("\(error)\n".utf8))
    exit(1)
}
