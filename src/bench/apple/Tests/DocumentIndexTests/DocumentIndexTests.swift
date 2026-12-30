import DocumentIndex
import Foundation
import XCTest

final class DocumentIndexTests: XCTestCase {
    func testMultilingualDocument() throws {
        let index = DocumentIndex("café\tשלום\nשלום", version: 7)
        XCTAssertEqual(index.bytes, 23)
        XCTAssertEqual(index.version, 7)
        XCTAssertEqual(index.words, ["café": 1, "שלום": 2])
        let data = try JSONEncoder().encode(index)
        XCTAssertEqual(try JSONDecoder().decode(DocumentIndex.self, from: data), index)
    }

    func testEmptyDocument() {
        XCTAssertTrue(DocumentIndex(" \n\t", version: 0).words.isEmpty)
    }
}
