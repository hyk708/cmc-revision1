// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

import {IntegrityRegistry} from "../src/IntegrityRegistry.sol";

interface Vm {
    function expectEmit(bool, bool, bool, bool, address) external;
}

contract IntegrityRegistryTest {
    Vm constant vm = Vm(address(uint160(uint256(keccak256("hevm cheat code")))));
    IntegrityRegistry registry = new IntegrityRegistry();

    function test_publishPackage_stores_sha256_proof_digest_and_emits_event() public {
        for (uint256 i = 0; i < 2; i++) {
            bytes memory proof = abi.encode(i);
            vm.expectEmit(true, true, true, true, address(registry));
            emit IntegrityRegistry.PackagePublished(i, address(this), "task", "digest", proof);
            require(registry.publishPackage("task", "digest", proof) == i);
            (address sender, bytes32 task, bytes32 digest, bytes32 proofDigest, uint256 height) =
                registry.publications(i);
            require(sender == address(this) && task == "task" && digest == "digest");
            require(height == block.number && proofDigest == sha256(proof));
        }
        require(registry.publicationCount() == 2);
    }

    function test_commitEvent_stores_record_and_increments_count() public {
        vm.expectEmit(true, true, true, true, address(registry));
        emit IntegrityRegistry.EventCommitted(0, address(this), "task", "actor", "event", "commitment");
        require(registry.commitEvent("task", "actor", "event", "commitment") == 0);
        (address sender, bytes32 task, bytes32 actor, bytes32 eventKey, bytes32 commitment, uint256 height) =
            registry.eventRecords(0);
        require(sender == address(this) && height == block.number && task == "task");
        require(actor == "actor" && eventKey == "event" && commitment == "commitment");
        require(registry.eventCount() == 1);
    }

    function testFuzz_publishPackage_digest_matches_sha256(bytes32 taskKey, bytes32 packageDigest, bytes calldata proof)
        public
    {
        uint256 index = registry.publishPackage(taskKey, packageDigest, proof);
        (, bytes32 task, bytes32 digest, bytes32 proofDigest,) = registry.publications(index);
        require(task == taskKey && digest == packageDigest && proofDigest == sha256(proof));
    }
}
