import Foundation

struct Index: Codable {
    let version: Int
    let bytes: Int
    let words: [String: Int]
}

func index(_ input: URL) throws {
    let text = try String(contentsOf: input, encoding: .utf8)
    var words: [String: Int] = [:]
    for word in text.split(whereSeparator: { $0.isWhitespace }) {
        words[String(word), default: 0] += 1
    }
    let document = Index(version: revision(), bytes: text.utf8.count, words: words)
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
