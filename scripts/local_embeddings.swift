// Read only locally installed resources. No model download.
import Foundation
import NaturalLanguage
let values = try JSONDecoder().decode([String].self, from: FileHandle.standardInput.readDataToEndOfFile())
var vectors: [[Double]] = []
if let model = NLEmbedding.sentenceEmbedding(for: .simplifiedChinese) {
    vectors = values.map { model.vector(for:$0) ?? [] }
    FileHandle.standardError.write(Data("Chinese sentence embedding\n".utf8))
} else if let model = NLEmbedding.wordEmbedding(for: .simplifiedChinese) {
    let tokenizer=NLTokenizer(unit:.word)
    tokenizer.setLanguage(.simplifiedChinese)
    for text in values {
        var result=Array(repeating:0.0,count:model.dimension)
        tokenizer.string=text
        tokenizer.enumerateTokens(in:text.startIndex..<text.endIndex) { range,_ in
            if let vector=model.vector(for:String(text[range])) {
                for i in vector.indices { result[i] += vector[i] }
            }
            return true
        }
        vectors.append(result)
    }
    FileHandle.standardError.write(Data("Chinese word embedding\n".utf8))
} else {
    FileHandle.standardError.write(Data("No local Chinese embeddings\n".utf8))
    exit(2)
}
FileHandle.standardOutput.write(try JSONEncoder().encode(vectors))
