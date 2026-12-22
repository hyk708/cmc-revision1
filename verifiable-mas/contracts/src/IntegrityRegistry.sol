// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

contract IntegrityRegistry {
    struct EventRecord {
        address submitter;
        bytes32 taskKey;
        bytes32 actorKey;
        bytes32 eventKey;
        bytes32 commitment;
        uint256 blockNumber;
    }

    struct Publication {
        address submitter;
        bytes32 taskKey;
        bytes32 packageDigest;
        bytes32 proofDigest;
        uint256 blockNumber;
    }

    uint256 public eventCount;
    uint256 public publicationCount;
    mapping(uint256 => EventRecord) public eventRecords;
    mapping(uint256 => Publication) private _publications;

    event EventCommitted(
        uint256 indexed index,
        address indexed submitter,
        bytes32 indexed taskKey,
        bytes32 actorKey,
        bytes32 eventKey,
        bytes32 commitment
    );
    event PackagePublished(
        uint256 indexed index, address indexed submitter, bytes32 indexed taskKey, bytes32 packageDigest, bytes proof
    );

    function commitEvent(bytes32 taskKey, bytes32 actorKey, bytes32 eventKey, bytes32 commitment)
        external
        returns (uint256 index)
    {
        index = eventCount++;
        eventRecords[index] = EventRecord(msg.sender, taskKey, actorKey, eventKey, commitment, block.number);
        emit EventCommitted(index, msg.sender, taskKey, actorKey, eventKey, commitment);
    }

    function publishPackage(bytes32 taskKey, bytes32 packageDigest, bytes calldata proof)
        external
        returns (uint256 index)
    {
        index = publicationCount++;
        _publications[index] = Publication(msg.sender, taskKey, packageDigest, sha256(proof), block.number);
        emit PackagePublished(index, msg.sender, taskKey, packageDigest, proof);
    }

    function publications(uint256 index)
        external
        view
        returns (address submitter, bytes32 taskKey, bytes32 packageDigest, bytes32 proofDigest, uint256 blockNumber)
    {
        Publication storage record = _publications[index];
        return (record.submitter, record.taskKey, record.packageDigest, record.proofDigest, record.blockNumber);
    }
}
