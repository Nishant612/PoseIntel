import numpy as np
import pytest
import torch

from phase16_extract import metadata
from phase16_train import partition, assemble, combine, Supervised


def test_recording_and_duplicate_priority():
    def row(subject,clip,digest):
        return dict(subject=subject,clip=clip,hashes=[digest],visible=np.ones(6,bool))
    rows = [row("ID4","Read1_id4","A"), row("ID1","Read1_id1","B"),
            row("ID3","Hand1_id3","C"), row("ID2","Hand2_id2","C"),
            row("ID2","Write1_id2","D")]
    assert partition(rows)==dict(train=[4],validation=[2],test=[0])


def test_metadata_rejects_gaps_and_mixed_clips():
    names = [f"root/Reading/ID2/Read1_id2/file_frame{i}.png" for i in range(6)]
    assert metadata(names)==(1,"ID2","Read1_id2")
    with pytest.raises(ValueError):
        metadata(names[::-1])
    with pytest.raises(ValueError):
        metadata(names[:-1]+[names[-1].replace("ID2","ID1")])


def test_right_padding_is_ignored():
    net = Supervised().eval()
    w = torch.tensor([[-1,-1,-1,-1,0,1]])
    x,lengths,_,_ = assemble(torch.randn(2,192),w,None,torch.zeros(1,3))
    assert lengths.tolist()==[2]
    expected = net(x,lengths)
    x[:,2:]=999
    torch.testing.assert_close(net(x,lengths),expected)


def test_fallback_is_exact():
    base = torch.tensor([[.4,.3,.3],[.7,.2,.1]])
    result = combine(base,torch.zeros(2,3),torch.tensor([1,6]),.5)
    assert torch.equal(result[0],base[0])
    assert not torch.equal(result[1],base[1])
    torch.testing.assert_close(result.sum(1),torch.ones(2))
