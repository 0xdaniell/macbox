public struct DocumentIndex: Codable, Equatable {
    public let version: Int
    public let bytes: Int
    public let words: [String: Int]

    public init(_ text: String, version: Int) {
        var counts: [String: Int] = [:]
        for word in text.split(whereSeparator: { $0.isWhitespace }) {
            counts[String(word), default: 0] += 1
        }
        self.version = version
        bytes = text.utf8.count
        words = counts
    }
}
